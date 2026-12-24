import io
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from benchmark import (BenchError, Result, Sample, csv_report, history, list_models, measure,
                       normalize_url, run_batch, summarize)


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == '/redirect/models':
            self.send_response(302)
            self.send_header('Location', '/v1/models')
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"data":[{"id":"model-a"},{"id":"model-b"}]}')

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if payload['model'] == 'denied':
            self.send_error(401, 'private_server_message')
            return
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        self.wfile.write(b': keepalive\n\ndata: {"choices":[{"delta":{"role":"assistant"}}]}\n\n')
        self.wfile.write(b'data: {"choices":[{"delta":{"content":"private_reply"}}]}\n\n')
        if 'stream_options' in payload:
            self.wfile.write(b'data: {"choices":[],"usage":{"completion_tokens":12}}\n\n')
        self.wfile.write(b'data: [DONE]\n\n')


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Fixture)
        cls.base = f'http://127.0.0.1:{cls.server.server_port}/v1'
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_endpoint_and_redirect(self):
        for url in ['http://some.host', 'https://me:key@example.org', 'file:///secret',
                    'https://example.org/?key=secret', 'http://localhost.evil', 'https://[broken']:
            with self.assertRaises(BenchError):
                normalize_url(url)
        with self.assertRaisesRegex(BenchError, 'HTTP 302'):
            list_models(self.base.replace('/v1', '/redirect'), 'private_key')

    def test_stream_usage_optional(self):
        self.assertEqual(list_models(self.base, ''), ['model-a', 'model-b'])
        for usage in [True, False]:
            sample = measure(self.base, '', 'model-a', threading.Event(), usage)
            self.assertEqual(sample.tokens, 12 if usage else None)
            self.assertLessEqual(sample.first, sample.total)

    def test_visible_text_ignores_reasoning(self):
        raw = b'data: {"choices":[{"delta":{"reasoning_content":"internal"}}]}\n\n'
        raw += b'data: {"choices":[{"delta":{"content":" "}}]}\n\n'
        raw += b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n'
        with patch('benchmark.request', return_value=io.BytesIO(raw)), \
             patch('benchmark.time.monotonic', side_effect=range(50)):
            result = measure(self.base, '', 'a', threading.Event())
        self.assertEqual(result.first, 7)
        self.assertEqual(result.total, 10)

    def test_incomplete_and_empty(self):
        for raw, error in [(b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\n', 'incomplete'),
                           (b'data: [DONE]\n\n', 'empty'), (b'data: bad\n\n', 'format')]:
            with patch('benchmark.request', return_value=io.BytesIO(raw)):
                with self.assertRaisesRegex(BenchError, error):
                    measure(self.base, '', 'a', threading.Event())

    def test_partial_failure_and_cancel(self):
        results = []
        stop = threading.Event()
        run_batch(self.base, 'private_key', ['denied', 'model-a'], 2, stop, True, results.append)
        self.assertEqual(results[-2].error, 'HTTP 401')
        self.assertEqual(results[-1].successes, 2)
        self.assertNotIn('private_', repr(results))
        stop.set()
        run_batch(self.base, '', ['a'], 1, stop, True, results.append)
        self.assertEqual(len(results), 4)

    def test_medians_and_report(self):
        result = summarize('=test', [Sample(1, 3, 30), Sample(3, 5, None)], ['HTTP 429'])
        self.assertEqual(result, Result('=test', 2, 3, 2, 4, 10, 'HTTP 429'))
        self.assertIn("'=test", csv_report([('time', result)]))

    def test_history_isolated_and_limited(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp):
            results = [summarize(str(i), [], ['HTTP 429']) for i in range(105)]
            rows = history(self.base, [('2026-01-01 12:00:00', r) for r in results])
            self.assertEqual(rows[0][0], '2026-01-01 12:00:00')
            self.assertEqual(len(rows), 100)
            self.assertEqual(rows[0][1], results[-1])
            self.assertFalse(history(self.base + '/other'))
            self.assertNotIn(self.base.encode(), next(Path(tmp).rglob('*.sqlite3')).read_bytes())
