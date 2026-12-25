import unittest
from unittest.mock import patch

from updates import RELEASES, latest_release, version_tuple


class UpdateTests(unittest.TestCase):
    def test_numeric_versions(self):
        self.assertGreater(version_tuple('v1.10.0'), version_tuple('1.9.9'))
        for value in ('latest', 'v1.1.0-beta', '1.2', '1.2.3/download', None):
            with self.assertRaises(ValueError):
                version_tuple(value)

    @patch('updates.urlopen')
    def test_only_accept_project_tags(self, opener):
        response = opener.return_value.__enter__.return_value
        response.url = RELEASES + '/tag/v1.2.3'
        self.assertEqual(latest_release(), 'v1.2.3')
        self.assertEqual(opener.call_args.args[0].get_method(), 'HEAD')
        response.url = 'https://example.org/releases/tag/v1.2.3'
        with self.assertRaises(ValueError):
            latest_release()
