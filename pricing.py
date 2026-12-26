"""Per-client USD rates for one million tokens; zero is a valid explicit rate."""

import re
import sqlite3
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime

from pathlens import data_dir, digest


def rate_key(client, model):
    if client == 'All':
        client, _, model = model.partition(' / ')
    return digest(client + '\n' + model)


def parse_rates(fields):
    if len(fields) != 4:
        raise ValueError
    rates = []
    for raw in fields:
        if not isinstance(raw, str):
            raise ValueError
        value = raw.strip()
        if value and not re.fullmatch(r'(?:[0-9]{1,7}(?:\.[0-9]{0,8})?|\.[0-9]{1,8})', value):
            raise ValueError
        rates.append(Decimal(value) if value else None)
    return tuple(rates)


PRICE_DATE = '2026-12-26'
BUILTIN = {
    name: parse_rates(values.split('/')) for name, values in {
        'gpt-6.3-astra': '8/0.4/10/40',
        'gpt-6.2-astra': '8/0.4/10/40',
        'gpt-6.2-sol': '2/0.1/2.5/10',
        'gpt-6.1-sol': '2/0.1/2.5/10',
        'gpt-6.1-terra': '1/0.05/1.25/5',
        'gpt-6-astra': '10/1/12.5/50',
        'gpt-6-sol': '2/0.2/2.5/10',
        'gpt-6-luna': '0.1/0.01/0.125/0.5',
        'gpt-5.6-sol': '5/0.5/6.25/30',
        'gpt-5.6-terra': '2/0.2/2.5/12',
        'gpt-5.6-luna': '0.2/0.02/0.25/1.2',
        'gpt-5.4-mini': '0.75/0.075//4.5',
        'gpt-5.2': '1.75/0.175//14',
        'claude-opus-4-6': '5/0.5/6.25/25',
        'claude-opus-4-7': '5/0.5/6.25/25',
        'claude-opus-4-8': '5/0.5/6.25/25',
        'claude-sonnet-4-6': '3/0.3/3.75/15',
        'claude-sonnet-4-5-20250929': '3/0.3/3.75/15',
        'claude-haiku-4-5-20251001': '1/0.1/1.25/5',
        'gemini-2.5-flash-lite': '0.1/0.01//0.4',
        'deepseek-flash': '0.30/0.006//1.20',
        'deepseek-v4-pro': '1.32/0.044//3.96',
        'glm-5.4': '1.4/0.26//4.4',
        'glm-5.3': '1.4/0.26//4.4',
        'glm-5.3-flash': '0.15/0.03//0.50',
        'glm-5.3-flashx': '0.37/0.075//1.25',
        'glm-5.2': '1.4/0.26//4.4',
        'glm-5.1': '1.4/0.26//4.4',
        'glm-5': '1/0.2//3.2',
        'glm-4.7': '0.6/0.11//2.2',
        'glm-4.7-flashx': '0.07/0.01//0.4',
        'kimi-k2.6': '0.95/0.16//4',
        'kimi-k2.7-code': '0.95/0.19//4',
        'kimi-k2.7-code-highspeed': '1.90/0.38//8',
        'minimax-m4': '0.80/0.05//3.10',
        'minimax-m4-highspeed': '1.60/0.10//6.20',
        'qwen3.5-flash': '0.10///0.40',
    }.items()
}


ALIASES = {
    'deepseek-v4-flash': 'deepseek-flash',
    'deepseek-v4.1-flash-1214': 'deepseek-flash',
    'deepseek-v4-pro-0813': 'deepseek-v4-pro',
    'claude-sonnet-4-5': 'claude-sonnet-4-5-20250929',
    'claude-haiku-4-5': 'claude-haiku-4-5-20251001',
}


def reference_name(client, name):
    if client == 'All':
        name = name.partition(' / ')[2]
    model = name.rsplit('/', 1)[-1].strip().lower()
    if model in BUILTIN:
        return model
    if model in ALIASES:
        return ALIASES[model]
    dated = re.fullmatch(r'(.+)-([0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{8})', model)
    if dated and dated[1] in BUILTIN:
        try:
            datetime.strptime(dated[2].replace('-', ''), '%Y%m%d')
        except ValueError:
            return None
        return dated[1]
    return None


def suggested_template(name):
    model = name.rsplit('/', 1)[-1].strip().lower()
    if re.fullmatch(r'(?:[a-z0-9]+-)?deepseek-v4[.-]1-flash(?:-[0-9]{4})?(?:-p)?', model):
        return 'deepseek-flash'
    match = re.fullmatch(r'(?:[a-z0-9]+-)?glm-([45])[-.]([0-9])(-flashx?)?(?:-p)?', model)
    if match:
        candidate = f'glm-{match[1]}.{match[2]}' + (match[3] or '')
        if candidate in BUILTIN:
            return candidate
    return None


def builtin_rates(client, name):
    return BUILTIN.get(reference_name(client, name))


def scaled_fields(model, factor):
    if not re.fullmatch(r'[0-9]{1,3}(?:[.][0-9]{1,6})?', factor):
        raise ValueError
    values = []
    for price in BUILTIN[model]:
        if price is None:
            values.append('')
            continue
        value = price * Decimal(factor)
        rounded = value.quantize(Decimal('0.00000001'), rounding=ROUND_HALF_UP)
        if value and not rounded:
            raise ValueError
        values.append(format(rounded.normalize(), 'f'))
    return values


def model_rates(client, name, rates):
    if rates is None:
        return None
    key = rate_key(client, name)
    return rates[key] if key in rates else builtin_rates(client, name)


def store_rates(key=None, fields=None):
    directory = data_dir()
    target = directory / 'rates.sqlite3'
    if key is None and not target.exists():
        return {}
    directory.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(target, timeout=2)
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS prices (id TEXT PRIMARY KEY, input TEXT, read TEXT, write TEXT, output TEXT)')
            if key is not None:
                rates = parse_rates(fields)
                if all(rate is None for rate in rates):
                    db.execute('DELETE FROM prices WHERE id=?', (key,))
                else:
                    db.execute('INSERT OR REPLACE INTO prices VALUES (?,?,?,?,?)', (key, *fields))
            rows = db.execute('SELECT id, input, read, write, output FROM prices')
            return {name: parse_rates(values) for name, *values in rows}
    finally:
        db.close()


@dataclass(frozen=True)
class Estimate:
    amounts: tuple
    savings: Decimal | None

    @property
    def total(self):
        return sum(self.amounts)


def quantities(row):
    return row.inputs - row.cached - row.written, row.cached, row.written, row.outputs


def estimate(row, rates):
    if row.unknown_cache or row.unclassified or rates is None:
        return None
    counts = quantities(row)
    if any(n < 0 or (n and price is None) for n, price in zip(counts, rates)):
        return None
    costs = tuple(n * (price or Decimal(0)) / 1_000_000 for n, price in zip(counts, rates))
    savings = None
    if rates[0] is not None:
        savings = row.inputs * rates[0] / 1_000_000 - sum(costs[:3])
    return Estimate(costs, savings)


@dataclass(frozen=True)
class CostSummary:
    estimates: dict
    subtotal: Decimal | None
    savings: Decimal | None
    priced_tokens: int
    total_tokens: int

    @property
    def coverage(self):
        if not self.total_tokens:
            return '—'
        if self.priced_tokens == self.total_tokens:
            return '100%'
        percent = self.priced_tokens * 1000 // self.total_tokens
        if self.priced_tokens and not percent:
            return '<0.1%'
        return f'{percent / 10:g}%'


def summarize_costs(models, client, rates):
    estimates = {}
    priced_tokens = 0
    total_tokens = 0
    for name, row in models.items():
        total_tokens += row.total
        result = estimate(row, model_rates(client, name, rates))
        if result is not None:
            estimates[name] = result
            priced_tokens += row.total
    subtotal = sum(item.total for item in estimates.values()) if estimates else None
    savings = None
    if estimates and all(item.savings is not None for item in estimates.values()):
        savings = sum(item.savings for item in estimates.values())
    return CostSummary(estimates, subtotal, savings, priced_tokens, total_tokens)


def money(value, exchange=None):
    if value is None:
        return '—'
    symbol = '$'
    if exchange is not None:
        value *= exchange
        symbol = '¥'
    if 0 < abs(value) < Decimal('0.0001'):
        return f'< {symbol}0.0001' if value > 0 else f'> -{symbol}0.0001'
    return f'{symbol}{value:,.4f}'
