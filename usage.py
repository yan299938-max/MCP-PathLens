"""Aggregate Codex rollout counters locally without storing conversation contents."""

import csv
import io
import json
import ntpath
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from pathlens import default_config
from pricing import estimate, model_rates


@dataclass
class Usage:
    total: int = 0
    inputs: int = 0
    cached: int = 0
    outputs: int = 0
    reasoning: int = 0
    unknown_cache: int = 0
    written: int = 0

    def add(self, other):
        self.total += other.total
        self.inputs += other.inputs
        self.cached += other.cached
        self.outputs += other.outputs
        self.reasoning += other.reasoning
        self.unknown_cache += other.unknown_cache
        self.written += other.written

    @property
    def cache_rate(self):
        if not self.inputs or self.unknown_cache:
            return None
        return self.cached / self.inputs

    @property
    def unclassified(self):
        return self.total - self.inputs - self.outputs


@dataclass
class LogData:
    client: str = 'Codex'
    buckets: dict = field(default_factory=lambda: defaultdict(Usage))
    hourly: dict = field(default_factory=lambda: defaultdict(int))
    started: dict = field(default_factory=dict)
    skipped: int = 0
    duplicates: int = 0
    files: int = 0
    events: int = 0

    def record(self, local_time, model, directory, session, change):
        day = local_time.date()
        self.buckets[day, model, directory, session].add(change)
        self.hourly[day, model, directory, local_time.hour] += change.total
        self.events += 1

    def activity(self, daily, model=None, project=None):
        hours = [0] * 24
        nights = set()
        for (day, name, directory, hour), count in self.hourly.items():
            if day not in daily or (model is not None and name != model):
                continue
            if project is not None and directory != project:
                continue
            hours[hour] += count
            if hour < 6 and count:
                nights.add(day)
        longest = run = 0
        for counts in daily.values():
            run = run + 1 if counts.total else 0
            longest = max(longest, run)
        return Activity(tuple(hours), longest, len(nights))

    def summarize(self, days, end, model=None, group='model', project=None):
        daily = {end - timedelta(days=i): Usage() for i in reversed(range(days))}
        groups = defaultdict(Usage)
        total = Usage()
        for (day, name, directory, session), counts in self.buckets.items():
            if day not in daily or (model is not None and model != name):
                continue
            if project is not None and project != directory:
                continue
            if group == 'client':
                key = name.partition(' / ')[0] if self.client == 'All' else self.client
            else:
                key = {'model': name, 'project': directory, 'session': session}[group]
            daily[day].add(counts)
            groups[key].add(counts)
            total.add(counts)
        return total, daily, dict(sorted(groups.items(), key=lambda item: -item[1].total))


@dataclass(frozen=True)
class Activity:
    hours: tuple[int, ...]
    streak: int
    nights: int

    @property
    def peak(self):
        return self.hours.index(max(self.hours)) if any(self.hours) else None

    @property
    def periods(self):
        return [sum(self.hours[start:start+6]) for start in range(0, 24, 6)]


def project_key(value):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        return ''
    if value.startswith('/') and not value.startswith('//'):
        return value.rstrip('/') or '/'
    if value.startswith('\\\\?\\UNC\\'):
        value = '\\\\' + value[8:]
    return ntpath.normcase(ntpath.normpath(value.removeprefix('\\\\?\\')))


def number(value):
    return type(value) is int and 0 <= value < 2**63


def counters(data):
    if not isinstance(data, dict):
        return None
    inputs, outputs = data.get('input_tokens'), data.get('output_tokens')
    total = data.get('total_tokens')
    if total is None and number(inputs) and number(outputs):
        total = inputs + outputs
    if not number(total):
        return None
    if not number(inputs) or not number(outputs) or inputs + outputs != total:
        return Usage(total=total, unknown_cache=1)
    cache = data.get('cached_input_tokens')
    reasoning = data.get('reasoning_output_tokens')
    written = data.get('cache_write_input_tokens', 0)
    known = number(cache) and number(written) and cache + written <= inputs
    return Usage(total, inputs, cache if known else 0, outputs,
                 reasoning if number(reasoning) and reasoning <= outputs else 0, int(not known and inputs > 0),
                 written if known else 0)


def increment(current, previous, last):
    if current is None:
        return last
    if previous is None or current.total < previous.total:
        # A partial log can start with a large inherited counter. Only date the last call.
        if last and 0 < last.total < current.total:
            return last
        return current
    delta = current.total - previous.total
    if not delta:
        return Usage()
    if last and last.total == delta and not last.unclassified and not last.unknown_cache:
        return last
    inputs = current.inputs - previous.inputs
    outputs = current.outputs - previous.outputs
    cache = current.cached - previous.cached
    reasoning = current.reasoning - previous.reasoning
    if min(inputs, outputs) < 0 or inputs + outputs != delta:
        return Usage(total=delta, unknown_cache=1)
    written = current.written - previous.written
    known = not (current.unknown_cache or previous.unknown_cache) and min(cache, written) >= 0 and cache + written <= inputs
    return Usage(delta, inputs, cache if known else 0, outputs,
                 reasoning if 0 <= reasoning <= outputs else 0, int(not known and inputs > 0), written if known else 0)


def read_rollout(path, result, seen):
    session = path.name
    directory = ''
    started = None
    model = ''
    previous = None
    with path.open('rb') as stream:
        for raw in stream:
            if not any(tag in raw for tag in (b'"session_meta"', b'"turn_context"', b'"token_count"')):
                continue
            try:
                event = json.loads(raw)
                payload = event['payload']
                kind = event['type']
                if not isinstance(payload, dict):
                    continue
                if kind == 'session_meta':
                    identifier = payload.get('id') or payload.get('session_id')
                    if isinstance(identifier, str) and identifier:
                        session = identifier
                    directory = project_key(payload.get('cwd'))
                    try:
                        started = datetime.fromisoformat(payload.get('timestamp')).astimezone()
                    except (TypeError, ValueError, OSError, OverflowError):
                        started = None
                    continue
                if kind == 'turn_context':
                    directory = project_key(payload.get('cwd')) or directory
                    name = payload.get('model')
                    model = name if isinstance(name, str) and name.isprintable() and len(name) <= 180 else ''
                    continue
                if kind != 'event_msg' or payload.get('type') != 'token_count':
                    continue
                info = payload.get('info')
                if not info:
                    continue
                if not isinstance(info, dict):
                    raise ValueError
                stamp = datetime.fromisoformat(event['timestamp'])
                local_time = stamp.astimezone()
                current = counters(info.get('total_token_usage'))
                last = counters(info.get('last_token_usage'))
            except (KeyError, TypeError, ValueError, OverflowError, OSError, RecursionError):
                result.skipped += 1
                continue
            key = (session, stamp, current.total if current else None, last.total if last else None)
            if key in seen:
                result.duplicates += 1
                if current and (previous is None or current.total > previous.total):
                    previous = current
                continue
            change = increment(current, previous, last)
            if current is not None:
                previous = current
            elif last is not None:
                # Resume from the next event's last usage after a gap in cumulative counters.
                previous = None
            if change is None:
                result.skipped += 1
                continue
            seen.add(key)
            if not change.total:
                result.duplicates += 1
                continue
            first = started or local_time
            result.started[session] = min(first, result.started.get(session, first))
            result.record(local_time, model, directory, session, change)


def scan_usage(home=None):
    home = home or default_config().parent
    result = LogData()
    seen = set()
    for name in ('sessions', 'archived_sessions'):
        for path in (home / name).rglob('rollout-*.jsonl'):
            try:
                read_rollout(path, result, seen)
                result.files += 1
            except OSError:
                result.skipped += 1
    return result


def usage_csv(daily, models, prices=None, client='Codex'):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(['group', 'label', 'total_tokens', 'input_tokens', 'cached_input_tokens',
                     'output_tokens', 'reasoning_output_tokens', 'unclassified_tokens', 'cache_ratio',
                     'cache_write_tokens', 'client_scope', 'model_estimate_usd', 'model_cache_savings_usd'])
    for group, values in [('day', daily), ('model', models)]:
        for key, row in values.items():
            label = str(key or 'Unknown')
            if label.lstrip().startswith(('=', '+', '-', '@')):
                label = "'" + label
            result = None
            if group == 'model' and prices is not None:
                result = estimate(row, model_rates(client, key, prices))
            writer.writerow([group, label, row.total, row.inputs, row.cached if not row.unknown_cache else None,
                             row.outputs, row.reasoning, row.unclassified, row.cache_rate,
                             row.written if not row.unknown_cache else None, client,
                             result.total if result else None, result.savings if result else None])
    return '\ufeff' + buf.getvalue()


def demo_usage():
    result = LogData()
    projects = ('PathLens', 'LabViewer', 'Notes', 'SignalKit', 'WebPortal')
    for i in range(365):
        day = date.today() - timedelta(days=i)
        if i > 6 and (i * 13) % 19 < 5:
            continue
        for j, model in enumerate(('demo-coder', 'demo-flash', 'demo-reasoning')):
            inputs = (52 + (i * 37 + j * 13) % 91) * (3-j) * 1000
            inputs = inputs * (1 + (i * 17 % 11)) // 5
            outputs = inputs // (8 + j)
            cached = inputs * (55 + (i * 11 + j * 3) % 39) // 100
            session = f'demo-{i:03}-{j}'
            hour = (i * 7 + j * 5 + 9) % 24
            result.started[session] = datetime.combine(day, datetime.min.time()).replace(hour=hour)
            project = projects[(i + j) % len(projects)]
            result.record(result.started[session], model, project, session,
                          Usage(inputs + outputs, inputs, cached, outputs, outputs // 3))
    return result
