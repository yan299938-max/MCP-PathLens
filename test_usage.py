import csv
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from usage import Usage, project_key, scan_usage, usage_csv


def counts(n):
    return dict(input_tokens=8*n, cached_input_tokens=6*n, output_tokens=2*n,
                reasoning_output_tokens=n, total_tokens=10*n)


def event(when, cumulative, last):
    return dict(type='event_msg', timestamp=when.astimezone(timezone.utc).isoformat(),
                payload=dict(type='token_count', info=dict(total_token_usage=cumulative,
                                                           last_token_usage=last)))


class UsageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.before = datetime(2026, 5, 1, 23, 59).astimezone()
        self.after = self.before + timedelta(minutes=2)
        self.end = self.after.date()

    def log(self, records, folder='sessions', filename='rollout-one.jsonl', session='same'):
        path = self.home / folder / filename
        path.parent.mkdir(exist_ok=True)
        records = [dict(type='session_meta', payload=dict(id=session)), *records]
        path.write_text(''.join(json.dumps(r) + '\n' for r in records), encoding='utf-8')
        return path

    def test_dates_models_and_duplicate_archive(self):
        records = [dict(type='turn_context', payload=dict(model='a')),
                   event(self.before, counts(2), counts(2)),
                   event(self.after, counts(2), counts(2)),
                   dict(type='turn_context', payload=dict(model='b')),
                   event(self.after, counts(5), counts(3))]
        self.log(records)
        self.log(records, 'archived_sessions', 'rollout-copy.jsonl')
        data = scan_usage(self.home)
        total, daily, models = data.summarize(7, self.end)
        self.assertEqual(total, Usage(50, 40, 30, 10, 5))
        self.assertEqual(total.cache_rate, .75)
        self.assertEqual(len(daily), 7)
        self.assertEqual(list(models), ['b', 'a'])
        self.assertEqual(data.summarize(1, self.end)[0].total, 30)
        self.assertEqual(data.summarize(7, self.end, 'a')[0].total, 20)
        activity = data.activity(daily)
        self.assertEqual(activity.hours[23], 20)
        self.assertEqual(activity.hours[0], 30)
        self.assertEqual((activity.streak, activity.nights, activity.peak), (2, 1, 0))
        self.assertEqual(sum(activity.hours), total.total)

    def test_activity_boundaries_and_filters(self):
        records = []
        for i, hour in enumerate([0, 5, 6, 12, 18, 23]):
            cwd = '/a' if i < 3 else '/b'
            records.append(dict(type='turn_context', payload=dict(model=str(i % 2), cwd=cwd)))
            records.append(event(self.after.replace(hour=hour), counts(i+1), counts(1)))
        self.log(records)
        data = scan_usage(self.home)
        _, daily, _ = data.summarize(1, self.end)
        activity = data.activity(daily)
        self.assertEqual(activity.periods, [20, 10, 10, 20])
        self.assertEqual(activity.nights, 1)
        self.assertEqual(data.activity(daily, '0', '/a').periods, [10, 10, 0, 0])
        self.assertEqual(data.activity(daily, project='/b').nights, 0)
        self.assertIsNone(data.activity({}).peak)

    def test_partial_and_reset(self):
        self.log([event(self.before, counts(100), counts(2)),
                  event(self.after, counts(102), counts(2)),
                  event(self.after, counts(1), counts(1))])
        self.assertEqual(scan_usage(self.home).summarize(7, self.end)[0].total, 50)

    def test_missing_last_breakdown_uses_delta(self):
        self.log([event(self.before, counts(5), None),
                  event(self.after, counts(8), {'total_tokens': 30})])
        self.assertEqual(scan_usage(self.home).summarize(1, self.end)[0], Usage(30, 24, 18, 6, 3))

    def test_last_only_and_unknown_cache(self):
        last = counts(2)
        del last['cached_input_tokens']
        self.log([event(self.before, counts(1), counts(1)), event(self.after, None, last),
                  event(self.after, counts(4), counts(1))])
        result = scan_usage(self.home).summarize(7, self.end)[0]
        self.assertEqual(result.total, 40)
        self.assertIsNone(result.cache_rate)

    def test_export_ignores_prompt_and_escapes_formulas(self):
        path = self.log([dict(type='turn_context', payload=dict(model='=demo', cwd='private_folder')),
                         dict(type='response_item', payload=dict(content='private_message')),
                         event(self.after, counts(1), counts(1))])
        with path.open('ab') as out:
            out.write(b'{"type":"token_count"')
        data = scan_usage(self.home)
        self.assertEqual(data.skipped, 1)
        _, daily, models = data.summarize(1, self.end)
        report = usage_csv(daily, models)
        self.assertNotIn('private_', report)
        self.assertEqual(list(csv.reader(report.splitlines()))[-1][1], "'=demo")

    def test_empty_home(self):
        data = scan_usage(self.home)
        self.assertEqual(data.files, 0)
        self.assertEqual(data.summarize(30, self.end)[0], Usage())

    def test_project_and_session_splits(self):
        first = dict(type='turn_context', payload=dict(model='a', cwd='D:/work/one'))
        second = dict(type='turn_context', payload=dict(model='b', cwd='D:/other/one'))
        self.log([first, event(self.before, counts(2), counts(2)), second,
                  event(self.after, counts(3), counts(1))], session='private_id')
        self.log([first, event(self.after, counts(4), counts(4))], filename='rollout-two.jsonl')
        data = scan_usage(self.home)
        key = project_key('d:/WORK/one/')
        total, days, projects = data.summarize(365, self.end, group='project')
        self.assertEqual(len(days), 365)
        self.assertEqual([row.total for row in projects.values()], [60, 10])
        self.assertEqual(total.total, 70)
        _, _, sessions = data.summarize(365, self.end, group='session', project=key)
        self.assertEqual(sessions['private_id'].total, 20)
        self.assertEqual(data.summarize(1, self.end, 'a', project=key)[0].total, 40)
        _, daily, models = data.summarize(365, self.end, project=key)
        exported = usage_csv(daily, models)
        self.assertNotIn('private_id', exported)
        self.assertNotIn('work', exported)

    def test_unknown_directory_and_model(self):
        self.log([event(self.after, counts(1), None)])
        data = scan_usage(self.home)
        self.assertEqual(data.summarize(1, self.end, group='project')[2][''].total, 10)
        self.assertEqual(data.summarize(1, self.end, project='')[0].total, 10)
        self.assertEqual(data.summarize(1, self.end, project='missing')[0].total, 0)
