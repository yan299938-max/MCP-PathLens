import csv
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from clients import (cline_extension_match, cline_family_roots, cline_record, cline_usage, combine, gemini_usage,
                     scan_claude, scan_cline_family, scan_gemini, scan_opencode)
from pricing import (estimate, money, parse_rates, rate_key, reference_name, scaled_fields, suggested_template,
                     store_rates, summarize_costs)
from settings import parse_exchange
from usage import LogData, Usage, counters, increment, usage_csv
from trends import compare_periods, project_month
from home import parse_budget, week_series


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

    def test_claude_same_time_and_total_without_ids(self):
        path = self.home / 'projects/example/log.jsonl'
        path.parent.mkdir(parents=True)
        events = [dict(type='assistant', sessionId='s', timestamp=self.stamp,
                       message=dict(model=name, usage=dict(input_tokens=8, output_tokens=2)))
                  for name in ('first', 'second', 'first')]
        path.write_text(chr(10).join(map(json.dumps, events)))
        data = scan_claude(self.home)
        self.assertEqual((data.events, data.duplicates), (2, 1))
        self.assertEqual(data.summarize(1, self.end)[0].total, 20)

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

    def test_cline_task_files_and_deduplication(self):
        ts = int(self.now.timestamp() * 1000)
        finished = lambda index: dict(type='say', say='api_req_finished', ts=ts + index,
                                      request=dict(tokensIn=40, tokensOut=10, cacheReads=30, cacheWrites=5,
                                                   model='sonnet', provider='anthropic'))
        (self.home / 'tasks' / 'one').mkdir(parents=True)
        rows = [finished(0), dict(type='say', say='text'), finished(0), finished(1)]
        (self.home / 'tasks' / 'one' / 'ui_messages.json').write_text(json.dumps(rows))
        (self.home / 'tasks' / 'two').mkdir()
        (self.home / 'tasks' / 'two' / 'claude_messages.json').write_text(
            json.dumps([dict(type='say', say='api_req_finished', ts=ts, request=dict(tokensIn=20, tokensOut=5))]))
        (self.home / 'tasks' / 'two' / 'notes.txt').write_text('not a message file')
        data = scan_cline_family('Cline', [self.home])
        total = data.summarize(1, self.end)[0]
        self.assertEqual((data.files, data.duplicates), (2, 1))
        self.assertEqual(total, Usage(125, 100, 60, 25, written=10))
        self.assertEqual(data.summarize(1, self.end, group='model')[2],
                         {'anthropic/sonnet': Usage(100, 80, 60, 20, written=10),
                          '': Usage(25, 20, 0, 5)})

    def test_cline_request_fallbacks_and_bad_records(self):
        ts = int(self.now.timestamp() * 1000)
        self.assertIsNone(cline_record(dict(type='ask', ask='text'), 't'))
        text = json.dumps(dict(tokensIn=10, tokensOut=3, cacheReads=4, cacheWrites=1, model='m'))
        raw, msg, outputs, reported = cline_record(dict(type='say', say='api_req_finished', ts=ts, text=text), 't')
        self.assertEqual((reported, outputs), (10, 3))
        _, model, key, usage = cline_usage(raw, msg, outputs, reported)
        self.assertEqual((model, usage.total, usage.written), ('m', 13, 1))
        info = dict(modelId='m2', providerId='openrouter')
        _, fallback_model, _, fallback_usage = cline_usage(dict(tokensIn=5, tokensOut=2), dict(ts=ts, modelInfo=info), 2, 5)
        self.assertEqual((fallback_model, fallback_usage.total), ('openrouter/m2', 7))
        with self.assertRaises(ValueError):
            cline_record(dict(type='say', say='api_req_finished', ts=ts,
                              request=dict(tokensIn='10', tokensOut=1)), 't')
        with self.assertRaises(ValueError):
            cline_usage(dict(tokensIn=5, tokensOut=2, cacheReads=9), dict(ts=ts), 2, 5)
        with self.assertRaises(ValueError):
            cline_usage(dict(tokensIn=5, tokensOut=2), dict(), 2, 5)

    def test_cline_family_roots_separate_the_tools(self):
        storage = self.home / 'AppData' / 'Code' / 'User' / 'globalStorage'
        (storage / 'saoudrizwan.claude-dev' / 'tasks' / 'one').mkdir(parents=True)
        (storage / 'roocodeinc.roo-cline' / 'tasks' / 'two').mkdir(parents=True)
        (storage / 'other').mkdir()
        with patch.dict(os.environ, APPDATA=str(self.home / 'AppData')):
            cline = cline_family_roots('cline')
            roo = cline_family_roots('roo')
        self.assertIn(storage / 'saoudrizwan.claude-dev', cline)
        self.assertNotIn(storage / 'roocodeinc.roo-cline', cline)
        self.assertEqual(roo, [storage / 'roocodeinc.roo-cline'])

    def test_cline_extension_match(self):
        self.assertTrue(cline_extension_match('saoudrizwan.claude-dev', 'cline'))
        self.assertTrue(cline_extension_match('roocodeinc.roo-cline', 'roo'))
        self.assertFalse(cline_extension_match('roocodeinc.roo-cline', 'cline'))
        self.assertFalse(cline_extension_match('saoudrizwan.claude-dev', 'roo'))
        self.assertFalse(cline_extension_match('anthropic.claude-code', 'cline'))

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
    def test_matching_keeps_route_overrides_separate(self):
        names = ['first/openai/GPT-6.2-SOL', 'second/gpt-6.2-sol-2026-12-01']
        models = {'Codex / ' + name: Usage(1_000_000, 1_000_000) for name in names}
        summary = summarize_costs(models, 'All', {})
        self.assertEqual(summary.subtotal, 4)
        rates = {rate_key('Codex', names[0]): parse_rates(['0', '', '', ''])}
        self.assertEqual(summarize_costs(models, 'All', rates).subtotal, 2)
        self.assertEqual(summarize_costs(models, 'All', rates).coverage, '100%')
        self.assertEqual(reference_name('Codex', 'provider/deepseek-v4-flash'), 'deepseek-flash')
        for invalid in ['provider/auto', 'gpt-6.2-sol-2026-02-30', 'vendor/glm-5.4-other', 'deepseek']:
            self.assertIsNone(reference_name('Codex', invalid))

    def test_suggestions_require_explicit_confirmation(self):
        for name, template in [('demo-glm-5-4-p', 'glm-5.4'),
                               ('example-deepseek-v4-1-flash-1001-p', 'deepseek-flash')]:
            self.assertEqual(suggested_template(name), template)
            self.assertEqual(suggested_template('Claude Code / ' + name), template)
            self.assertIsNone(reference_name('Codex', name))
            self.assertIsNone(summarize_costs({name: Usage(1, 1)}, 'Codex', {}).subtotal)
        self.assertIsNone(suggested_template('router/auto'))

    def test_multiplier_and_currency(self):
        self.assertEqual(scaled_fields('glm-5.4', '0.5'), ['0.7', '0.13', '', '2.2'])
        self.assertEqual(scaled_fields('deepseek-flash', '0'), ['0', '0', '', '0'])
        self.assertEqual(money(Decimal('2.5'), parse_exchange('7.2')), '¥18.0000')
        self.assertEqual(money(None, Decimal('7')), '—')
        for invalid in ('-1', 'NaN', '1000', '0.1234567'):
            with self.assertRaises(ValueError):
                scaled_fields('glm-5', invalid)
            with self.assertRaises(ValueError):
                parse_exchange(invalid)
        with self.assertRaises(ValueError):
            parse_exchange('0')

    def test_broken_price_database_does_not_trigger_builtin_fallback(self):
        from usage_page import UsagePage
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp):
            target = Path(tmp) / 'MCP-PathLens' / 'rates.sqlite3'
            target.parent.mkdir()
            target.write_bytes(b'broken database')
            rates = UsagePage.load_rates()
            self.assertIsNone(rates)
            models = {'gpt-6.2-sol': Usage(100, 100)}
            self.assertIsNone(summarize_costs(models, 'Codex', rates).subtotal)
            self.assertEqual(target.read_bytes(), b'broken database')
            with self.assertRaises(ValueError):
                parse_rates([None, '', '', ''])

    def test_week_series_distinguishes_free_missing_and_partial_days(self):
        data = LogData()
        data.record(datetime(2025, 12, 31), 'free', '', 'a', Usage(100, 100))
        data.record(datetime(2026, 1, 1), 'gpt-6.2-sol', '', 'b', Usage(100, 100))
        data.record(datetime(2026, 1, 1), 'unknown', '', 'c', Usage(20, 20))
        data.record(datetime(2026, 1, 2), 'gpt-6.2-sol', '', 'd', Usage(500_000, 500_000))
        rates = {rate_key('Codex', 'free'): parse_rates(['0'] * 4)}
        week = week_series(combine([data]), date(2026, 1, 2), rates)
        self.assertEqual(len(week), 7)
        self.assertEqual(week[0], (date(2025, 12, 27), 0, None))
        self.assertEqual(week[-3][1:], (100, 0))
        self.assertEqual(week[-2][1:], (120, None))
        self.assertEqual(week[-1][1:], (500_000, Decimal('1')))

    def test_budget_validation(self):
        self.assertIsNone(parse_budget(''))
        self.assertEqual(parse_budget('0.01'), Decimal('0.01'))
        for invalid in ('0', '-2', '1e3', 'NaN', '0.001', '100000000'):
            with self.assertRaises(ValueError):
                parse_budget(invalid)

    def test_reference_prices_in_combined_view_and_export(self):
        models = {'Codex / gpt-6.2-sol': Usage(1_000_000, 800_000, 400_000, 200_000)}
        self.assertEqual(summarize_costs(models, 'All', {}).subtotal, Decimal('2.84'))
        exported = usage_csv({}, models, {}, 'All')
        row = next(csv.DictReader(exported.lstrip(chr(0xfeff)).splitlines()))
        self.assertEqual(Decimal(row['model_estimate_usd']), Decimal('2.84'))
        rates = {rate_key('Codex', 'gpt-6.2-sol'): parse_rates(['0', '', '', '0'])}
        self.assertIsNone(summarize_costs(models, 'All', rates).subtotal)
        self.assertIsNone(summarize_costs({'gpt-6.2-sol-other': Usage(1, 1)}, 'Codex', {}).subtotal)

    def test_month_projection_and_incomplete_coverage(self):
        models = {'claude-sonnet-4-6': Usage(1_000_000, 1_000_000)}
        costs = summarize_costs(models, 'Claude Code', {})
        self.assertEqual(project_month(date(2024, 2, 10), costs), (2_900_000, Decimal('8.7')))
        self.assertEqual(project_month(date(2025, 2, 28), costs), (1_000_000, Decimal('3')))
        models['unknown'] = Usage(1, 1)
        partial = summarize_costs(models, 'Claude Code', {})
        self.assertEqual(project_month(date(2025, 1, 1), partial), (31_000_031, None))
        free = {rate_key('Codex', 'free'): parse_rates(['0'] * 4)}
        costs = summarize_costs({'free': Usage(10, 10)}, 'Codex', free)
        self.assertEqual(project_month(date(2025, 4, 15), costs), (20, 0))
        self.assertEqual(project_month(date(2025, 4, 15), summarize_costs({}, 'Codex', {})), (None, None))

    def test_adjacent_periods_across_new_year(self):
        daily = {date(2025, 12, 24): Usage(500), date(2025, 12, 25): Usage(80),
                 date(2025, 12, 31): Usage(20), date(2026, 1, 1): Usage(17),
                 date(2026, 1, 7): Usage(10), date(2026, 1, 8): Usage(999)}
        self.assertEqual(compare_periods(daily, date(2026, 1, 7), 7), (27, 100))
        self.assertEqual(compare_periods(daily, date(2026, 1, 7), 1), (10, 0))

    def test_coverage_weights_tokens_and_counts_free_usage(self):
        models = {'Codex / shared': Usage(90, 90), 'OpenCode / shared': Usage(10, 10)}
        rates = {rate_key('OpenCode', 'shared'): parse_rates(['0', '', '', ''])}
        summary = summarize_costs(models, 'All', rates)
        self.assertEqual(summary.coverage, '10%')
        self.assertEqual(summary.subtotal, 0)
        self.assertEqual(summary.total_tokens - summary.priced_tokens, 90)
        rates[rate_key('Codex', 'shared')] = parse_rates(['2', '', '', ''])
        summary = summarize_costs(models, 'All', rates)
        self.assertEqual(summary.coverage, '100%')
        self.assertEqual(summary.subtotal, Decimal('0.00018'))

    def test_incomplete_usage_cannot_round_up_to_full_coverage(self):
        models = {'full': Usage(9999, 9999), 'partial': Usage(1, 1, unknown_cache=1)}
        rates = {rate_key('Codex', name): parse_rates(['1'] * 4) for name in models}
        self.assertEqual(summarize_costs(models, 'Codex', rates).coverage, '99.9%')
        self.assertEqual(summarize_costs({}, 'Codex', rates).coverage, '—')
        self.assertIsNone(summarize_costs(models, 'Codex', {}).subtotal)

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
