"""Per-client USD rates for one million tokens; zero is a valid explicit rate."""

import re
import sqlite3
from dataclasses import dataclass
from decimal import Decimal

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
        value = raw.strip()
        if value and not re.fullmatch(r'(?:[0-9]{1,7}(?:\.[0-9]{0,8})?|\.[0-9]{1,8})', value):
            raise ValueError
        rates.append(Decimal(value) if value else None)
    return tuple(rates)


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
            return {name: parse_rates(values) for name, *values in db.execute('SELECT * FROM prices')}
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


def money(value):
    if value is None:
        return '—'
    if 0 < abs(value) < Decimal('0.0001'):
        return '< $0.0001' if value > 0 else '> -$0.0001'
    return f'${value:,.4f}'
