import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dashboard import differences

from pathlens import (
    EN_RULES, HISTORY_LIMIT, RULES, ConfigError, baseline_path, check_path, compare,
    inspect_service, read_baseline, read_history,
    report, save_baseline, scan, snapshot,
)


class PathLensTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.source = self.folder / 'config.toml'
        self.entry = self.folder / '测试 bridge.py'
        self.entry.touch()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=temp.name))

    def load(self, text):
        self.source.write_text(text, encoding='utf-8-sig')
        return scan(self.source)

    def test_update_breaks_script_with_unchanged_config(self):
        old = self.load(f'[mcp_servers.x]\ncommand="python"\nargs=[{json.dumps(str(self.entry))}]')
        self.assertEqual(old[0].checks[1].code, 'script')
        save_baseline(self.source, old)
        self.entry.unlink()
        new = scan(self.source)
        self.assertEqual(new[0].state, 'error')
        _, previous = read_baseline(self.source)
        changes, removed = compare(new, previous)
        self.assertEqual(changes['x'], ['args[0]  脚本文件存在 → 路径不存在'])
        self.assertEqual(removed, 0)

    def test_change_and_removal(self):
        old = self.load('[mcp_servers.a]\ncommand="unresolved_1"\n[mcp_servers.b]\nenabled=false')
        new = self.load('[mcp_servers.a]\ncommand="unresolved_2"\n[mcp_servers.c]\nurl="https://example.invalid"')
        changes, removed = compare(new, snapshot(old))
        self.assertEqual(changes, {'a': ['command 路径已变化'], 'c': ['新增服务']})
        self.assertEqual(removed, 1)
        self.assertEqual(compare(new, None), ({}, 0))
        self.assertEqual(differences(snapshot(new), snapshot(old)), (1, 1, 1))
        self.assertEqual(differences({}, snapshot(old)), (0, 0, 2))
        self.assertEqual(differences(snapshot(old), snapshot(old)), (0, 0, 0))

    def test_failed_config_never_discloses_input(self):
        with self.assertRaises(ConfigError) as result:
            self.load('[mcp_servers.secret]\ncommand = SECRET_SENTINEL')
        self.assertNotIn('SECRET', str(result.exception))
        with self.assertRaises(ConfigError):
            self.load('mcp_servers = 13')

    def test_hidden_fields_and_corrupt_baseline(self):
        current = self.load('[mcp_servers.private_service]\ncommand="private_command"\n'
                            'env={TOKEN="private_token"}\nargs=["--token", "private_value"]\n'
                            '[mcp_servers.web]\nurl="https://private_domain"')
        save_baseline(self.source, current)
        raw = baseline_path(self.source).read_text()
        self.assertNotIn('private_', raw + report(current, snapshot(current)))
        self.assertIsNone(read_baseline(self.folder / 'other.toml')[1])
        baseline_path(self.source).write_text('[]')
        self.assertIsNone(read_baseline(self.source)[1])

    def test_unc_relative_and_variable(self):
        self.assertEqual(check_path('cwd', r'\\host\files').code, 'external')
        self.assertEqual(check_path('cwd', 'relative').code, 'relative')
        self.assertEqual(check_path('command', '%HOME%/bin').code, 'variable')

    def test_path_lookup_and_types(self):
        with patch.dict(os.environ, PATH=str(Path(sys.executable).parent)):
            self.assertEqual(check_path('command', Path(sys.executable).name).code, 'path')
        self.assertEqual(check_path('command', str(self.folder)).code, 'wrong_file')
        self.assertEqual(check_path('cwd', str(self.entry)).code, 'wrong_dir')
        self.assertEqual(check_path('cwd', str(self.folder)).code, 'dir')
        self.assertEqual(check_path('command', sys.executable).code, 'file')

    def test_disabled_remote_and_bad_fields(self):
        self.assertEqual(inspect_service({'enabled': False})[0].code, 'disabled')
        self.assertEqual(inspect_service({'url': 'https://example.invalid'})[0].code, 'remote')
        for config in ({}, {'enabled': 1}, {'command': 12}, {'command': 'x', 'url': 'y'},
                       {'command': 'python', 'args': [123]}):
            self.assertEqual(inspect_service(config)[-1].code, 'invalid')

    def test_empty_or_missing_source(self):
        with self.assertRaises(ConfigError):
            scan(self.source)
        self.assertEqual(self.load(''), [])

    def test_legacy_history_retention_and_isolation(self):
        old = self.load('[mcp_servers.legacy]\nenabled=false')
        legacy = {'version': 1, 'time': '2026-01-01T00:00:00', 'items': snapshot(old)}
        path = baseline_path(self.source)
        path.parent.mkdir()
        path.write_text(json.dumps(legacy))
        current = self.load('[mcp_servers.new]\ncommand="private_command"')
        save_baseline(self.source, current)
        history = read_history(self.source)
        self.assertEqual(history[1]['items'], legacy['items'])
        self.assertEqual(compare(current, history[1]['items'], True), ({'new': ['New service']}, 1))
        self.assertEqual(read_history(self.folder / 'other.toml'), [])
        for _ in range(HISTORY_LIMIT):
            save_baseline(self.source, current)
        history = read_history(self.source)
        self.assertEqual(len(history), HISTORY_LIMIT)
        self.assertNotIn('private_command', path.read_text())
        self.assertEqual(history[-1]['items'], snapshot(current))

    def test_unreadable_history_preserved(self):
        save_baseline(self.source, [])
        path = baseline_path(self.source)
        path.write_text('broken')
        with self.assertRaises(ConfigError):
            save_baseline(self.source, [])
        self.assertEqual(path.read_text(), 'broken')

    def test_english_report_and_errors(self):
        self.assertEqual(EN_RULES.keys(), RULES.keys())
        services = self.load('[mcp_servers.private_name]\ncommand="private_command"')
        text = report(services, {}, True)
        self.assertIn('New service', text)
        self.assertNotIn('private_', text)
        self.source.write_text('private_key=invalid')
        with self.assertRaisesRegex(ConfigError, 'Invalid TOML'):
            scan(self.source, True)

    def test_relative_script_uses_explicit_working_directory(self):
        service = {'command': 'python', 'args': [self.entry.name], 'cwd': str(self.folder)}
        self.assertEqual(inspect_service(service)[-1].code, 'script')
        self.entry.unlink()
        self.assertEqual(inspect_service(service)[-1].code, 'missing')
        del service['cwd']
        self.assertEqual(inspect_service(service)[-1].code, 'relative')
