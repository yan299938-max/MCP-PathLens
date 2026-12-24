import tempfile
import unittest
from datetime import date
from pathlib import Path

from PIL import Image

from usage import LogData, Usage, demo_usage
from usage_report import periods, render_report, save_png, summarize_report


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.data = LogData()
        self.today = date(2025, 1, 1)
        self.data.buckets[date(2024, 1, 1), 'older', '/old', 's0'] = Usage(2, 2)
        self.data.buckets[date(2024, 2, 29), 'alpha', '/a', 's1'] = Usage(10, 9, 6, 1)
        self.data.buckets[self.today, 'alpha', '/a', 's1'] = Usage(50, 45, 30, 5)
        self.data.buckets[self.today, 'beta', '/b', 's2'] = Usage(30, 20, 1, 10)
        self.choices = periods(self.data, self.today, 7, self.today, False)

    def test_calendar_and_rolling_windows(self):
        current, prior, rolling, filtered = self.choices
        year = summarize_report(self.data, prior)
        self.assertEqual(len(year.daily), 366)
        self.assertEqual(year.peak, date(2024, 2, 29))
        self.assertEqual(year.activity.streak, 1)
        self.assertEqual(year.total.total, 12)
        summary = summarize_report(self.data, rolling)
        self.assertEqual(len(summary.daily), 365)
        self.assertEqual((summary.total.total, summary.active, summary.projects, summary.sessions), (90, 2, 2, 2))
        self.assertEqual(summary.models, [('alpha', 60), ('beta', 30)])
        self.assertEqual(summarize_report(self.data, current, 'beta', '/b').total.total, 80)
        self.assertEqual(summarize_report(self.data, filtered, 'beta', '/b').total.total, 30)
        self.assertIsNone(summarize_report(self.data, filtered, 'alpha', '/b'))

    def test_rhythm_matches_filters_without_model_names(self):
        data = demo_usage()
        selected = periods(data, date.today(), 7, None, False)[-1]
        report = summarize_report(data, selected, 'demo-flash')
        self.assertEqual(report.total.total, sum(report.activity.periods))
        self.assertEqual(report.activity.streak, 7)
        image = render_report(report, english=True, rhythm=True)
        report.models = [('private_model', 12)]
        self.assertEqual(image.tobytes(), render_report(report, english=True, rhythm=True).tobytes())
        self.assertEqual(image.size, (1080, 1440))

    def test_anonymized_pixels_and_atomic_write(self):
        summary = summarize_report(self.data, self.choices[0])
        hidden = render_report(summary, english=True, hide_models=True)
        summary.models = [('renamed', 50), ('other', 30)]
        self.assertEqual(hidden.tobytes(), render_report(summary, english=True, hide_models=True).tobytes())
        self.assertNotEqual(hidden.tobytes(), render_report(summary, english=True).tobytes())
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'summary.png'
            save_png(hidden, target)
            with Image.open(target) as image:
                self.assertEqual(image.size, (1080, 1440))
                self.assertEqual(image.tobytes(), hidden.tobytes())
            with self.assertRaises(ValueError):
                save_png(hidden, target.with_suffix('.txt'))
