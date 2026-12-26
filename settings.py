"""Local display and comparison settings. All stored prices remain in USD."""

import re
import tkinter as tk
from decimal import Decimal
from tkinter import ttk

from home import parse_budget


def parse_exchange(text):
    if not text:
        return None
    if not re.fullmatch(r'[0-9]{1,3}(?:[.][0-9]{1,6})?', text) or Decimal(text) <= 0:
        raise ValueError
    return Decimal(text)


def show_settings(app):
    t, colors = app.tr, app.colors
    window = tk.Toplevel(app.root, bg=colors['card'], padx=24, pady=18)
    window.title(t('设置', 'Settings'))
    window.transient(app.root)
    window.grab_set()
    window.bind('<Escape>', lambda event: window.destroy())
    app.label(window, t('设置', 'Settings'), 16, bold=True).grid(row=0, column=0, sticky='w', pady=(0, 8))

    def option(row, label, values, chosen):
        app.label(window, label).grid(row=row, column=0, sticky='w', padx=(0, 18), pady=5)
        field = ttk.Combobox(window, values=values, state='readonly', width=18)
        field.current(int(chosen))
        field.grid(row=row, column=1, sticky='ew', pady=5)
        return field

    def amount(row, label, value):
        app.label(window, label).grid(row=row, column=0, sticky='w', pady=6)
        field = tk.Entry(window, bg=colors['soft'], fg=colors['ink'], insertbackground=colors['ink'],
                         font=('Consolas', 11), bd=0, width=16)
        field.insert(0, str(value or ''))
        field.grid(row=row, column=1, sticky='ew', ipady=6, pady=5)
        return field

    language = option(1, t('语言', 'Language'), ['简体中文', 'English'], app.english)
    theme = option(2, t('主题', 'Theme'), [t('浅色', 'Light'), t('深色', 'Dark')], app.dark)
    refresh = option(3, t('自动刷新', 'Refresh logs'), [t('关闭', 'Off'), t('每 5 分钟', 'Every 5 minutes')], app.home.auto)
    currency = option(4, t('显示币种', 'Display currency'), ['USD', 'CNY'], app.exchange is not None)
    exchange = amount(5, t('汇率 · 1 美元兑人民币', 'CNY per USD'), app.exchange)
    def currency_changed(event=None):
        exchange.configure(state='normal' if currency.current() else 'disabled', disabledbackground=colors['soft'])

    currency.bind('<<ComboboxSelected>>', currency_changed)
    currency_changed()
    budget = amount(6, t('月度预算（美元）', 'Monthly budget (USD)'), app.home.budget)
    subscription = amount(7, t('每月订阅费（美元）', 'Monthly plan (USD)'), app.subscription)
    hint = t('汇率由你填写。预算和订阅费可留空。单价和 CSV 使用美元。',
             'Enter your own rate. Budget and plan are optional. Prices and CSV use USD.')
    status = app.label(window, hint, 9, 'muted')
    status.configure(wraplength=round(390*app.scale), justify='left')
    status.grid(row=8, column=0, columnspan=2, sticky='w', pady=9)

    def save():
        try:
            rate = parse_exchange(exchange.get().strip()) if currency.current() else None
            if currency.current() and rate is None:
                raise ValueError
            limit = parse_budget(budget.get().strip())
            fee = parse_budget(subscription.get().strip())
        except ValueError:
            status.configure(fg=colors['error'], text=t('请填正数。人民币需汇率，金额最多两位小数。',
                             'Enter positive values. CNY needs a rate. USD amounts allow two decimals.'))
            return
        app.exchange, app.subscription = rate, fee
        app.home.budget = limit
        app.home.auto = bool(refresh.current())
        app.home.schedule()
        app.english = bool(language.current())
        app.dark = bool(theme.current())
        window.destroy()
        app.save_preferences()
        app.build()

    app.button(window, t('取消', 'Cancel'), window.destroy).grid(row=9, column=0, sticky='w')
    app.button(window, t('保存设置', 'Save settings'), save, True).grid(row=9, column=1, sticky='e')
