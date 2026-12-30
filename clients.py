"""Read local usage metadata from supported clients without starting them."""

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from usage import LogData, Usage, number, project_key, scan_usage

CLIENTS = ('Codex', 'Claude Code', 'Gemini CLI', 'OpenCode', 'Cline', 'Roo Code')
BAD_RECORD = (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError, RecursionError)


def tokens(*values):
    if not all(number(v) for v in values):
        raise ValueError('Invalid token count')
    return sum(values)


def model_id(value):
    return value if isinstance(value, str) and value.isprintable() and len(value) <= 180 else ''


def record(data, timestamp, model, cwd, session, usage):
    if not usage.total:
        return
    local = timestamp.astimezone()
    data.started[session] = min(data.started.get(session, local), local)
    data.record(local, model_id(model), project_key(cwd), session, usage)


def json_lines(path, data):
    with path.open('rb') as stream:
        for raw in stream:
            if not raw.strip():
                continue
            try:
                item = json.loads(raw)
                if isinstance(item, dict):
                    yield item
                else:
                    data.skipped += 1
            except (ValueError, RecursionError):
                data.skipped += 1


def scan_claude(root):
    data = LogData(client='Claude Code')
    # A single response can be repeated once per content block. Keep the most complete counter.
    best = {}
    for path in (root / 'projects').rglob('*.jsonl'):
        try:
            for event in json_lines(path, data):
                if event.get('type') != 'assistant':
                    continue
                try:
                    message = event['message']
                    raw = message.get('usage')
                    if not raw or message.get('model') == '<synthetic>':
                        continue
                    read = raw.get('cache_read_input_tokens', 0)
                    write = raw.get('cache_creation_input_tokens', 0)
                    inputs = tokens(raw['input_tokens'], read, write)
                    outputs = raw['output_tokens']
                    usage = Usage(tokens(inputs, outputs), inputs, read, outputs, written=write)
                    if not usage.total:
                        continue
                    moment = datetime.fromisoformat(event['timestamp']).astimezone()
                    session = str(event.get('sessionId') or path.name)
                    key = message.get('id') or event.get('requestId') or event.get('uuid')
                    if not key:
                        key = (session, moment, message.get('model'), inputs, read, write, outputs)
                    if key in best:
                        data.duplicates += 1
                        if best[key][-1].total >= usage.total:
                            continue
                    best[key] = moment, message.get('model'), event.get('cwd'), session, usage
                except BAD_RECORD:
                    data.skipped += 1
            data.files += 1
        except OSError:
            data.skipped += 1
    for entry in best.values():
        record(data, *entry)
    return data


def gemini_messages(path, data):
    if path.suffix == '.json':
        document = json.loads(path.read_bytes())
        return document.get('sessionId'), document.get('messages', [])
    session = None
    messages = []
    for row in json_lines(path, data):
        if 'sessionId' in row:
            session = row['sessionId']
        if '$set' in row:
            # JSONL snapshots replace preceding messages after edits or compaction.
            if 'messages' in row['$set']:
                messages = row['$set']['messages']
        elif row.get('type') == 'gemini':
            messages.append(row)
    return session, messages


def gemini_usage(raw):
    inputs = tokens(raw['input'])
    cached = raw.get('cached', 0)
    thought = raw.get('thoughts', 0)
    outputs = tokens(raw['output'], thought)
    total = tokens(raw.get('total', inputs + outputs))
    if not number(cached) or cached > inputs or total < inputs + outputs:
        raise ValueError('Inconsistent Gemini counts')
    return Usage(total, inputs, cached, outputs, thought, int('cached' not in raw and inputs > 0))


def scan_gemini(root):
    data = LogData(client='Gemini CLI')
    seen = set()
    for path in (root / 'tmp').glob('*/chats/session-*.json*'):
        if path.suffix not in ('.json', '.jsonl'):
            continue
        try:
            session, messages = gemini_messages(path, data)
            session = str(session or path.stem)
            if not isinstance(messages, list):
                raise ValueError
            data.files += 1
            for msg in messages:
                try:
                    if msg.get('type') != 'gemini' or not msg.get('tokens'):
                        continue
                    usage = gemini_usage(msg['tokens'])
                    stamp = datetime.fromisoformat(msg['timestamp'])
                    key = session, msg.get('id') or (stamp, usage.total)
                    if key in seen:
                        data.duplicates += 1
                        continue
                    record(data, stamp, msg.get('model'), msg.get('cwd'), session, usage)
                    seen.add(key)
                except BAD_RECORD:
                    data.skipped += 1
        except BAD_RECORD:
            data.skipped += 1
    return data


def scan_opencode(path):
    data = LogData(client='OpenCode')
    if not path.exists():
        return data
    sql = """SELECT m.session_id, m.time_created, s.directory, json_extract(m.data,'$.modelID'),
                    json_extract(m.data,'$.tokens')
             FROM message m LEFT JOIN session s ON m.session_id=s.id
             WHERE json_valid(m.data) AND json_extract(m.data,'$.role')='assistant'"""
    try:
        db = sqlite3.connect(path.absolute().as_uri() + '?mode=ro', uri=True, timeout=2)
        try:
            for session, ms, cwd, model, raw in db.execute(sql):
                if not raw:
                    continue
                try:
                    values = json.loads(raw)
                    cache = values.get('cache') or {}
                    read, write = cache.get('read', 0), cache.get('write', 0)
                    inputs = tokens(values['input'], read, write)
                    reasoning = values.get('reasoning', 0)
                    outputs = tokens(values['output'], reasoning)
                    total = values.get('total')
                    if total is None:
                        total = inputs + outputs
                    if total == inputs + values['output'] and reasoning <= values['output']:
                        outputs = values['output']
                    if not number(total) or total < inputs + outputs:
                        raise ValueError
                    usage = Usage(total, inputs, read, outputs, reasoning, written=write)
                    record(data, datetime.fromtimestamp(ms/1000, timezone.utc), model, cwd, session, usage)
                except BAD_RECORD:
                    data.skipped += 1
            data.files = 1
        finally:
            db.close()
    except sqlite3.Error:
        data.skipped += 1
    return data


def combine(sources):
    merged = LogData(client='All')
    for data in sources:
        prefix = data.client + ' / '
        for (day, model, project, session), row in data.buckets.items():
            merged.buckets[day, prefix + model, project, prefix + session].add(row)
        for (day, model, project, hour), total in data.hourly.items():
            merged.hourly[day, prefix + model, project, hour] += total
        merged.started.update({prefix + key: value for key, value in data.started.items()})
        merged.events += data.events
        merged.files += data.files
        merged.skipped += data.skipped
        merged.duplicates += data.duplicates
    return merged


def scan_clients():
    home = Path.home()
    claude = Path(os.getenv('CLAUDE_CONFIG_DIR') or home / '.claude')
    gemini = Path(os.getenv('GEMINI_CLI_HOME') or home) / '.gemini'
    database = Path(os.getenv('XDG_DATA_HOME') or home / '.local/share') / 'opencode/opencode.db'
    results = {}
    for client, reader, args in [('Codex', scan_usage, ()), ('Claude Code', scan_claude, (claude,)),
                                 ('Gemini CLI', scan_gemini, (gemini,)), ('OpenCode', scan_opencode, (database,))]:
        try:
            results[client] = reader(*args)
        except BAD_RECORD:
            results[client] = LogData(client=client, skipped=1)
    for client, kind in (('Cline', 'cline'), ('Roo Code', 'roo')):
        try:
            results[client] = scan_cline_family(client, cline_family_roots(kind))
        except (OSError, RecursionError):
            results[client] = LogData(client=client, skipped=1)
    results['All'] = combine(results.values())
    return results


def cline_family_roots(kind):
    home = Path.home()
    appdata = Path(os.getenv('APPDATA') or home / 'AppData' / 'Roaming')
    roots = [home / 'Documents' / 'Cline', home / '.cline'] if kind == 'cline' else []
    for editor in ('Code', 'Code - Insiders'):
        storage = appdata / editor / 'User' / 'globalStorage'
        if not storage.is_dir():
            continue
        for item in storage.iterdir():
            if not item.is_dir() or not (item / 'tasks').is_dir():
                continue
            if cline_extension_match(item.name, kind):
                roots.append(item)
    return roots


def cline_extension_match(name, kind):
    """Match a VS Code globalStorage extension folder to the Cline or Roo tool."""
    lowered = name.lower()
    if 'roo' in lowered:
        return kind == 'roo'
    return kind == 'cline' and ('cline' in lowered or 'claude-dev' in lowered)


def cline_record(message, task_id):
    if not isinstance(message, dict) or message.get('type') != 'say' or message.get('say') != 'api_req_finished':
        return None
    raw = message.get('request')
    if not isinstance(raw, dict):
        text = message.get('text')
        raw = json.loads(text) if isinstance(text, str) else None
        if not isinstance(raw, dict):
            return None
    outputs = raw.get('tokensOut')
    reported = raw.get('tokensIn')
    if number(outputs) and number(reported):
        return raw, message, outputs, reported
    raise ValueError('Incomplete request counters')


def cline_usage(raw, message, outputs, reported):
    reads = raw.get('cacheReads', 0)
    writes = raw.get('cacheWrites', 0)
    stamp = message.get('ts')
    info = message.get('modelInfo')
    if not number(reads) or not number(writes) or not number(stamp) or reported < reads + writes:
        raise ValueError('Inconsistent token counts')
    model = raw.get('model') or (info.get('modelId') if isinstance(info, dict) else None) or ''
    provider = raw.get('provider') or (info.get('providerId') if isinstance(info, dict) else None)
    if provider and model:
        model = f'{provider}/{model}'
    usage = Usage(reported + outputs, reported, reads, outputs, written=writes)
    moment = datetime.fromtimestamp(stamp / 1000, timezone.utc).astimezone()
    key = (stamp, model, reported, outputs, reads, writes)
    return moment, model, key, usage


def scan_cline_family(client, roots):
    data = LogData(client=client)
    for root in roots:
        tasks = root / 'tasks'
        if not tasks.is_dir():
            continue
        for task in tasks.iterdir():
            if not task.is_dir():
                continue
            rows = None
            for name in ('ui_messages.json', 'claude_messages.json'):
                path = task / name
                if not path.is_file():
                    continue
                try:
                    loaded = json.loads(path.read_bytes())
                except (ValueError, OSError, RecursionError):
                    data.skipped += 1
                else:
                    rows = loaded if isinstance(loaded, list) else None
                break
            if rows is None:
                continue
            data.files += 1
            best = {}
            for message in rows:
                try:
                    entry = cline_record(message, task.name)
                    if entry is None:
                        continue
                    raw, msg, outputs, reported = entry
                    moment, model, key, usage = cline_usage(raw, msg, outputs, reported)
                    key = (task.name, *key)
                    if key in best:
                        data.duplicates += 1
                        continue
                    best[key] = usage
                    record(data, moment, model, '', task.name, usage)
                except BAD_RECORD:
                    data.skipped += 1
    return data
