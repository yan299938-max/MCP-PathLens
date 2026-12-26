"""Local calendar comparisons for the selected client, model and project."""

import calendar
import tkinter as tk
from datetime import timedelta
from decimal import Decimal

from dashboard import panel
from pricing import summarize_costs


def compare_periods(daily, end, days):
    start = end - timedelta(days=days - 1)
    previous_start = start - timedelta(days=days)
    current = sum(row.total for day, row in daily.items() if start <= day <= end)
    previous = sum(row.total for day, row in daily.items() if previous_start <= day < start)
    return current, previous


def project_month(today, costs):
    length = calendar.monthrange(today.year, today.month)[1]
    tokens = round(Decimal(costs.total_tokens) * length / today.day) if costs.total_tokens else None
    amount = None
    if costs.subtotal is not None and costs.priced_tokens == costs.total_tokens:
        amount = costs.subtotal * length / today.day
    return tokens, amount


def show_trends(page, data):
    app = page.app
    t = app.tr
    today = page.day
    end = page.focus_day or today
    _, daily, _ = data.summarize(60, end, page.model, project=page.project)
    _, _, models = data.summarize(today.day, today, page.model, project=page.project)
    costs = summarize_costs(models, page.client, page.rates)
    tokens, amount = project_month(today, costs)

    window = tk.Toplevel(app.root, bg=app.colors['bg'], padx=20, pady=16)
    title = t('用量趋势与月末预测', 'Usage trends and monthly forecast')
    window.title('MCP PathLens · ' + title)
    window.transient(app.root)
    window.bind('<Escape>', lambda event: window.destroy())
    app.label(window, title, 16, bold=True).pack(anchor='w')
    scope = [t('全部客户端', 'All clients') if page.client == 'All' else page.client]
    if page.demo:
        scope = [t('离线示例', 'Offline demo')]
    if page.model is not None:
        scope.append(page.model or t('未知模型', 'Unknown model'))
    if page.project is not None:
        scope.append(page.project_label(page.project))
    subtitle = app.label(window, '  ·  '.join(scope), 10, 'muted')
    subtitle.configure(wraplength=round(640 * app.scale))
    subtitle.pack(anchor='w', pady=(2, 12))

    table = panel(app, window)
    table.pack(fill='x')
    headers = (t('时段', 'Period'), t('本期 Token', 'Tokens'), t('上期 Token', 'Prior tokens'),
               t('环比', 'Change'))
    for column, label in enumerate(headers):
        table.columnconfigure(column, weight=1)
        app.label(table, label, 10, 'muted').grid(row=0, column=column, sticky='w', padx=14, pady=8)
    for index, days in enumerate((1, 7, 30), 1):
        current, previous = compare_periods(daily, end, days)
        change = f'{(current - previous) / previous:+.1%}' if previous else '—'
        label = t(f'{days} 天', f'{days} days') if days > 1 else t('单日', 'Day')
        for column, value in enumerate((label, f'{current:,}', f'{previous:,}', change)):
            app.label(table, value, 11, 'change' if column == 3 else 'ink', True).grid(
                row=index, column=column, sticky='w', padx=14, pady=7)
    note = t(f'截至 {end}，对比紧邻的等长时段。上期为零时环比显示 —。',
             f'Through {end} vs. the preceding equal period. A zero baseline shows —.')
    app.label(window, note, 9, 'muted').pack(anchor='w', pady=(6, 16))

    app.label(window, t('本月预测', 'Monthly forecast') + f'  ·  {today:%Y-%m-01} – {today}',
              12, bold=True).pack(anchor='w', pady=(0, 8))
    cards = tk.Frame(window, bg=app.colors['bg'])
    cards.pack(fill='x')
    metrics = [(t('本月已用', 'Tokens so far'), f'{costs.total_tokens:,}'),
               (t('预计整月 Token', 'Projected tokens'), f'{tokens:,}' if tokens is not None else '—'),
               (t('预计整月费用', 'Projected cost'), app.money(amount))]
    for index, (label, value) in enumerate(metrics):
        cards.columnconfigure(index, weight=1, uniform='monthly')
        box = panel(app, cards)
        box.grid(row=0, column=index, sticky='ew', padx=(0, 6))
        app.label(box, label, 10, 'muted').pack(anchor='w', padx=12, pady=(8, 0))
        app.label(box, value, 13, 'ok', True).pack(anchor='w', padx=12, pady=(2, 8))
    note = t('按本月日均用量 × 当月天数推算。含今天，缺失日期按零计，月初波动较大。',
             'Calendar daily average × days in month. Includes today. Missing days count as zero.')
    if not costs.total_tokens:
        note += t(' 本月暂无记录。', ' No usage this month.')
    elif amount is None:
        note += t(f' 本月计价覆盖率 {costs.coverage}，全部计价后显示费用预测。',
                  f' {costs.coverage} priced. Full coverage is required for cost projection.')
    else:
        note += t(f' 本月累计估算 {app.money(costs.subtotal)}。', f' Estimated so far: {app.money(costs.subtotal)}.')
    footnote = app.label(window, note, 10, 'muted')
    footnote.configure(wraplength=round(620 * app.scale), justify='left')
    footnote.pack(anchor='w', pady=(10, 12))
    app.button(window, t('关闭', 'Close'), window.destroy).pack(anchor='e')
    window.grab_set()
