"""Streaming Chat Completions measurements. Never persist credentials or response text."""

import csv
import io
import json
import sqlite3
import time
from dataclasses import dataclass
from http.client import HTTPException
from statistics import median
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pathlens import data_dir, digest

PROMPT = 'List the integers from 1 through 40 in order, separated by spaces. Output only the numbers.'
LIMIT = 2 * 1024 * 1024


class BenchError(Exception):
    """Only fixed error codes and HTTP status numbers reach the UI."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def normalize_url(value):
    base = value.strip().rstrip('/')
    try:
        url = urlsplit(base)
        host = url.hostname
        port = url.port
    except ValueError:
        raise BenchError('url') from None
    if (not host or url.username is not None or url.query or url.fragment or port == 0
            or not base.isascii() or any(ord(c) <= 32 or c in '\\?#' for c in base)):
        raise BenchError('url')
    if url.scheme != 'https' and not (url.scheme == 'http' and host in {'127.0.0.1', 'localhost', '::1'}):
        raise BenchError('url')
    return base


def request(base, key, payload=None):
    endpoint = '/models' if payload is None else '/chat/completions'
    headers = {'Accept': 'application/json' if payload is None else 'text/event-stream'}
    if key:
        if not key.isascii() or not key.isprintable():
            raise BenchError('key')
        headers['Authorization'] = 'Bearer ' + key
    data = None
    if payload is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(payload).encode()
    req = Request(normalize_url(base) + endpoint, data=data, headers=headers)
    try:
        return build_opener(NoRedirect()).open(req, timeout=30)
    except HTTPError as exc:
        exc.close()
        raise BenchError(f'HTTP {exc.code}') from None
    except (URLError, OSError, ValueError):
        raise BenchError('connection') from None


def valid_model(value):
    return isinstance(value, str) and 0 < len(value) <= 180 and value.isprintable() and not any(
        c.isspace() or c in ',，' for c in value)


def list_models(base, key):
    with request(base, key) as response:
        raw = response.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise BenchError('size')
    try:
        models = json.loads(raw)['data']
        names = {item['id'] for item in models if isinstance(item, dict) and valid_model(item.get('id'))}
    except (KeyError, ValueError, TypeError):
        raise BenchError('format') from None
    if not names:
        raise BenchError('format')
    return sorted(names)


@dataclass(frozen=True)
class Sample:
    first: float
    total: float
    tokens: int | None


def events(response, stop, start):
    size = 0
    parts = []
    while True:
        if stop.is_set():
            raise BenchError('cancelled')
        raw = response.readline(LIMIT + 1)
        if time.monotonic() - start > 90:
            raise BenchError('timeout')
        size += len(raw)
        if size > LIMIT:
            raise BenchError('size')
        line = raw.rstrip(b'\r\n')
        if line.startswith(b'data:'):
            parts.append(line[5:].lstrip(b' '))
        elif not line and parts:
            yield b'\n'.join(parts)
            parts.clear()
        if not raw:
            break


def measure(base, key, model, stop, include_usage=True, modern=False):
    limit_field = 'max_completion_tokens' if modern else 'max_tokens'
    payload = {'model': model, 'stream': True, limit_field: 128,
               'messages': [{'role': 'user', 'content': PROMPT}]}
    if include_usage:
        payload['stream_options'] = {'include_usage': True}
    start = time.monotonic()
    first = tokens = None
    complete = False
    with request(base, key, payload) as response:
        for raw in events(response, stop, start):
            if raw.strip() == b'[DONE]':
                complete = True
                break
            try:
                chunk = json.loads(raw)
                if chunk.get('error'):
                    raise BenchError('stream')
                count = (chunk.get('usage') or {}).get('completion_tokens')
                if type(count) is int and 0 <= count <= 10**9:
                    tokens = count
                for choice in chunk.get('choices', []):
                    content = (choice.get('delta') or {}).get('content')
                    if first is None and isinstance(content, str) and content.strip():
                        first = time.monotonic() - start
                    if choice.get('finish_reason') is not None:
                        complete = True
            except (ValueError, TypeError, AttributeError):
                raise BenchError('format') from None
    if first is None:
        raise BenchError('empty')
    if not complete:
        raise BenchError('incomplete')
    return Sample(first, time.monotonic() - start, tokens)


@dataclass(frozen=True)
class Result:
    model: str
    successes: int
    attempts: int
    first: float | None
    total: float | None
    rate: float | None
    error: str


def summarize(model, samples, errors):
    def middle(values):
        return median(values) if values else None

    rates = [s.tokens / s.total for s in samples if s.tokens is not None and s.total > 0]
    return Result(model, len(samples), len(samples) + len(errors),
                  middle([s.first for s in samples]), middle([s.total for s in samples]),
                  middle(rates), ', '.join(dict.fromkeys(errors)))


def run_batch(base, key, models, rounds, stop, usage, notify, modern=False):
    # Alternate models between rounds to reduce bias from short network fluctuations.
    samples = {name: [] for name in models}
    errors = {name: [] for name in models}
    for _ in range(rounds):
        for name in models:
            if stop.is_set():
                return
            try:
                sample = measure(base, key, name, stop, usage, modern)
            except BenchError as exc:
                if stop.is_set():
                    return
                errors[name].append(str(exc))
            except (OSError, EOFError, HTTPException):
                errors[name].append('connection')
            else:
                samples[name].append(sample)
            notify(summarize(name, samples[name], errors[name]))


def history(base, results=()):
    """Store up to 100 model summaries per endpoint, indexed by a URL fingerprint."""
    directory = data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    endpoint = digest(normalize_url(base))
    db = sqlite3.connect(directory / 'benchmarks.sqlite3', timeout=2)
    try:
        with db:
            db.execute('''CREATE TABLE IF NOT EXISTS runs (
                endpoint TEXT, stamp TEXT, model TEXT, successes INTEGER, attempts INTEGER,
                first REAL, total REAL, rate REAL, error TEXT)''')
            if results:
                db.executemany('INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?)', [
                    (endpoint, stamp, r.model, r.successes, r.attempts, r.first, r.total, r.rate, r.error)
                    for stamp, r in results])
                db.execute('''DELETE FROM runs WHERE endpoint=? AND rowid NOT IN
                    (SELECT rowid FROM runs WHERE endpoint=? ORDER BY rowid DESC LIMIT 100)''',
                           (endpoint, endpoint))
            rows = db.execute('''SELECT stamp, model, successes, attempts, first, total, rate, error
                                 FROM runs WHERE endpoint=? ORDER BY rowid DESC LIMIT 100''', (endpoint,))
            return [(date, Result(*row)) for date, *row in rows]
    finally:
        db.close()


def csv_report(rows):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator='\n')
    writer.writerow(['time', 'model', 'successes', 'attempts', 'median_first_text_s',
                     'median_total_s', 'median_completion_tokens_per_total_s', 'error'])
    for date, result in rows:
        name = result.model
        if name.startswith(('=', '+', '-', '@')):
            name = "'" + name
        writer.writerow([date, name, result.successes, result.attempts, result.first,
                         result.total, result.rate, result.error])
    return '\ufeff' + output.getvalue()
