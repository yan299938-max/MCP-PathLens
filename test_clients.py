import csv
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from clients import combine, gemini_usage, scan_claude, scan_gemini, scan_opencode
from pricing import estimate, parse_rates, rate_key, store_rates
from usage import LogData, Usage, counters, increment, usage_csv


class ClientTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.now = datetime.now(timezone.utc)
        self.stamp = self.now.isoformat()
        self.end = self.now.astimezone().date()

    def test_claude_repeated_blocks_and_cache(self):
        path = self.home / 'projects/example/log.jsonl'
        path.parent.mkdir(parents=True)
        usage = dict(input_tokens=20, output_tokens=4, cache_read_input_tokens=10, cache_creation_input_tokens=3)
        event = dict(type='assistant', sessionId='s', timestamp=self.stamp,
                     message=dict(id='id', model='a', usage=usage))
        small = json.dumps(event)
        usage['output_tokens'] = 12
        path.write_text(small + '\n' + json.dumps(event) + '\n{bad')
        data = scan_claude(self.home)
        self.assertEqual((data.events, data.duplicates, data.skipped), (1, 1, 1))
        self.assertEqual(data.summarize(1, self.end)[0], Usage(45, 33, 10, 12, written=3))

    def test_gemini_json_and_jsonl_snapshots(self):
        folder = self.home / 'tmp/hash/chats'
        folder.mkdir(parents=True)
        msg = dict(type='gemini', model='fast', id='a', timestamp=self.stamp,
                   tokens=dict(input=40, cached=20, output=10, thoughts=5, total=55))
        snapshot = dict(sessionId='s', messages=[msg])
        (folder / 'session-a.json').write_text(json.dumps(snapshot))
        records = [{'sessionId': 's'}, dict(msg, id='removed'), {'$set': {'messages': [msg]}}, dict(msg, id='b')]
        (folder / 'session-b.jsonl').write_text('\n'.join(map(json.dumps, records)))
        data = scan_gemini(self.home)
        self.assertEqual((data.files, data.duplicates, data.events), (2, 1, 2))
        self.assertEqual(data.summarize(1, self.end)[0], Usage(110, 80, 40, 30, 10))
        self.assertEqual(gemini_usage(dict(input=40, cached=0, output=10, total=60)).unclassified, 10)

    def test_opencode_database(self):
        dbfile = self.home / 'opencode.db'
        self.assertEqual(scan_opencode(dbfile).files, 0)
        self.assertFalse(dbfile.exists())
        db = sqlite3.connect(dbfile)
        db.executescript('CREATE TABLE session (id TEXT,directory TEXT); CREATE TABLE message (session_id TEXT,time_created INTEGER,data TEXT);')
        for total in [39, 36]:
            raw = dict(input=10, output=6, reasoning=3, cache=dict(read=16, write=4), total=total)
            message = dict(role='assistant', modelID='a', tokens=raw)
            db.execute('INSERT INTO message VALUES (?,?,?)', ('s', int(self.now.timestamp()*1000), json.dumps(message)))
        db.commit()
        db.close()
        before = dbfile.read_bytes()
        data = scan_opencode(dbfile)
        self.assertEqual(data.summarize(1, self.end)[0], Usage(75, 60, 32, 15, 6, written=8))
        self.assertEqual(before, dbfile.read_bytes())

    def test_joined_clients_separate_same_names_and_sessions(self):
        sources = [LogData(client='Codex'), LogData(client='Claude Code')]
        for data in sources:
            data.started['session'] = self.now
            data.record(self.now.astimezone(), 'model', 'folder', 'session', Usage(10, 9, 0, 1))
        merged = combine(sources)
        total, daily, models = merged.summarize(1, self.end)
        self.assertEqual(len(models), 2)
        self.assertEqual(total.total, 20)
        self.assertEqual(sum(merged.activity(daily).hours), 20)
        self.assertEqual(len(merged.started), 2)
        clients = merged.summarize(1, self.end, group='client')[2]
        self.assertEqual({k: v.total for k, v in clients.items()}, {'Codex': 10, 'Claude Code': 10})
        self.assertEqual(rate_key('All', 'Codex / model'), rate_key('Codex', 'model'))
        self.assertNotEqual(rate_key('Claude Code', 'model'), rate_key('Codex', 'model'))


class CostTests(unittest.TestCase):
    def test_estimates_export_once_per_priced_model(self):
        rates = {rate_key('OpenCode', 'a'): parse_rates(['2', '0.25', '3', '8'])}
        row = Usage(1000000, 800000, 400000, 200000, written=100000)
        text = usage_csv({'today': row}, {'a': row, 'b': row}, rates, 'OpenCode')
        rows = list(csv.DictReader(text.lstrip(chr(0xfeff)).splitlines()))
        self.assertEqual(Decimal(rows[1]['model_estimate_usd']), Decimal('2.6'))
        self.assertEqual([rows[i]['model_estimate_usd'] for i in (0, 2)], ['', ''])

    def test_cache_cost_and_savings(self):
        row = Usage(1_000_000, 800_000, 400_000, 200_000, 50_000, written=100_000)
        result = estimate(row, parse_rates(['2', '0.25', '3', '8']))
        self.assertEqual(result.total, Decimal('2.6'))
        self.assertEqual(result.savings, Decimal('0.6'))
        self.assertIsNone(estimate(row, parse_rates(['2', '', '3', '8'])))
        self.assertIsNone(estimate(Usage(100, 50, 0, 20), parse_rates(['0']*4)))
        self.assertIsNone(estimate(Usage(100, 50, 0, 50, unknown_cache=1), parse_rates(['0']*4)))
        self.assertEqual(estimate(Usage(12, 10, 0, 2), parse_rates(['0', '', '', '0'])).total, 0)

    def test_codex_cache_writes(self):
        old = counters(dict(input_tokens=20, cached_input_tokens=3, output_tokens=1, cache_write_input_tokens=5))
        new = counters(dict(input_tokens=30, cached_input_tokens=4, output_tokens=3, cache_write_input_tokens=9))
        self.assertEqual(increment(new, old, None), Usage(12, 10, 1, 2, written=4))

    def test_local_rate_storage(self):
        for value in ('-1', 'NaN', '1e20', 'abc'):
            with self.assertRaises(ValueError):
                parse_rates([value]*4)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp):
            key = rate_key('Codex', 'private-model')
            store_rates(key, ['1', '.5', '', '2'])
            self.assertEqual(store_rates()[key], (1, Decimal('0.5'), None, 2))
            self.assertNotIn(b'private-model', next(Path(tmp).rglob('*.sqlite3')).read_bytes())
            self.assertEqual(store_rates(key, ['']*4), {})
