"""Interactive local cost calculator for the usage dashboard's current selection."""

import sqlite3
import tkinter as tk
from tkinter import messagebox

from dashboard import make_table, panel
from pricing import estimate, money, parse_rates, quantities, rate_key, store_rates


class CostDialog:
    def __init__(self, page):
        self.page = page
        self.app = app = page.app
        self.t = t = app.tr
        self.models = page.models
        self.client = page.client
        self.rates = dict(page.rates)
        self.selected = None
        self.loading = False
        c = app.colors
        self.dialog = w = tk.Toplevel(app.root, bg=c['bg'])
        w.title('MCP PathLens  ·  ' + t('费用估算', 'Cost estimate'))
        w.transient(app.root)
        w.grab_set()
        width = min(w.winfo_screenwidth()-40, round(992*app.scale))
        height = min(w.winfo_screenheight()-85, round(704*app.scale))
        w.geometry(f'{width}x{height}')
        w.minsize(min(width, 875), min(height, 585))
        w.bind('<Escape>', lambda _: self.close())
        w.protocol('WM_DELETE_WINDOW', self.close)
        main = tk.Frame(w, bg=c['bg'], padx=20, pady=16)
        main.pack(fill='both', expand=True)
        dates = list(page.export_days)
        source = t('全部客户端', 'All clients') if self.client == 'All' else self.client
        if page.demo:
            source = t('模拟数据 · 示例价格', 'Demo data and rates')
        top = tk.Frame(main, bg=c['bg'])
        top.pack(fill='x')
        app.label(top, t('费用估算', 'Cost estimate'), 16, bold=True).pack(side='left')
        app.label(top, f'{source}    /    {dates[0]} – {dates[-1]}', 10, 'muted').pack(side='right')
        cards = tk.Frame(main, bg=c['bg'])
        cards.pack(fill='x', pady=12)
        self.values = []
        for i, title in enumerate((t('已计价小计', 'Priced subtotal'), t('模型覆盖', 'Models priced'),
                                   t('缓存净节省', 'Net cache savings'))):
            cards.columnconfigure(i, weight=1, uniform='columns')
            box = panel(app, cards)
            box.grid(row=0, column=i, sticky='ew', padx=(0, 10 if i < 2 else 0))
            app.label(box, title, 9, 'muted').pack(anchor='w', padx=12, pady=(7, 0))
            label = app.label(box, '', 15, 'ok' if i == 0 else 'ink', True)
            label.pack(anchor='w', padx=12, pady=(0, 7))
            self.values.append(label)
        form = panel(app, main)
        form.pack(side='bottom', fill='x', pady=(10, 0))
        self.name = app.label(form, '', 10, bold=True)
        self.name.pack(fill='x', padx=14, pady=(10, 2))
        app.label(form, t('单价单位为美元 / 百万 Token。空白表示未知，免费请填 0。',
                          'USD per million tokens. Leave unknown rates blank. Enter 0 for free.'), 9, 'muted').pack(anchor='w', padx=14)
        fields = tk.Frame(form, bg=c['card'])
        fields.pack(fill='x', padx=14, pady=9)
        self.inputs = []
        self.details = []
        for i, title in enumerate((t('普通输入', 'Input'), t('缓存读取', 'Cache read'),
                                   t('缓存写入', 'Cache write'), t('输出（含推理）', 'Output incl. reasoning'))):
            fields.columnconfigure(i, weight=1, uniform='fields')
            box = tk.Frame(fields, bg=c['card'])
            box.grid(row=0, column=i, padx=(0, 8), sticky='ew')
            app.label(box, title, 9, 'muted').pack(anchor='w')
            var = tk.StringVar(w)
            entry = tk.Entry(box, textvariable=var, font=('Consolas', 12), width=10, relief='flat',
                             fg=c['ink'], bg=c['soft'], insertbackground=c['ink'])
            entry.pack(fill='x', ipady=6, pady=4)
            var.trace_add('write', self.calculate)
            self.inputs.append(var)
            detail = app.label(box, '', 9, 'muted')
            detail.pack(anchor='w')
            self.details.append(detail)
        buttons = tk.Frame(form, bg=c['card'])
        buttons.pack(fill='x', padx=14, pady=(0, 12))
        self.save = app.button(buttons, t('应用示例' if page.demo else '保存单价', 'Apply demo' if page.demo else 'Save rates'), self.apply, True)
        self.save.pack(side='right')
        app.button(buttons, t('关闭', 'Close'), self.close).pack(side='right', padx=10)
        self.status = app.label(buttons, '', 9, 'muted')
        self.status.pack(side='left')
        holder = panel(app, main)
        holder.pack(fill='both', expand=True)
        self.table = make_table(app, holder, [
            ('model', t('模型 · 点击编辑', 'Model · select to edit'), 330), ('tokens', 'Token', 130),
            ('cost', t('估算费用', 'Estimate'), 134), ('state', t('状态', 'Status'), 158)])
        self.names = list(self.models)
        for i, name in enumerate(self.names):
            self.table.insert('', 'end', iid=str(i))
        self.table.bind('<<TreeviewSelect>>', self.choose)
        self.table.selection_set('0')
        self.choose()

    def key(self):
        return rate_key(self.client, self.selected)

    def choose(self, event=None):
        selection = self.table.selection()
        if not selection:
            return
        name = self.names[int(selection[0])]
        if name == self.selected:
            return
        if not self.discard_ok():
            self.table.selection_set(str(self.names.index(self.selected)))
            return
        self.selected = name
        self.name.configure(text=name or self.t('未知模型', 'Unknown model'))
        self.loading = True
        rates = self.rates.get(self.key(), (None,)*4)
        self.initial = [format(v, 'f') if v is not None else '' for v in rates]
        for field, value in zip(self.inputs, self.initial):
            field.set(value)
        self.loading = False
        self.calculate()

    def fields(self):
        return [field.get().strip() for field in self.inputs]

    def calculate(self, *_):
        if self.loading:
            return
        t = self.t
        try:
            draft = parse_rates(self.fields())
        except ValueError:
            draft = None
        self.save.configure(state='normal' if draft is not None else 'disabled')
        priced = []
        for i, (name, row) in enumerate(self.models.items()):
            rates = draft if name == self.selected else self.rates.get(rate_key(self.client, name))
            result = estimate(row, rates)
            if result:
                priced.append(result)
                state = t('已计价', 'Priced')
            elif row.unknown_cache or row.unclassified:
                state = t('用量明细不全', 'Incomplete usage')
            else:
                state = t('缺少单价', 'Missing rates')
            if name == self.selected:
                for j, n in enumerate(quantities(row)):
                    count = '—' if row.unknown_cache and j < 3 else f'{n:,}'
                    self.details[j].configure(text=count + '  ·  ' + money(result.amounts[j] if result else None))
                if draft is None:
                    state = t('单价格式有误', 'Invalid rates')
                elif self.fields() != self.initial:
                    state = t('预览 · 未保存', 'Preview · unsaved')
            self.table.item(str(i), values=('  ' + (name or t('未知模型', 'Unknown')), f'{row.total:,}',
                                           money(result.total if result else None), state))
        subtotal = sum(r.total for r in priced) if priced else None
        savings = sum(r.savings for r in priced) if priced and all(r.savings is not None for r in priced) else None
        for label, text in zip(self.values, [money(subtotal), f'{len(priced)} / {len(self.models)}', money(savings)]):
            label.configure(text=text)
        msg = t('仅合计已计价模型。净节省以全部输入按普通价计算为基准。',
                'Priced models only. Savings compare with full-rate input.')
        if draft is None:
            msg = t('请输入非负数字，最多 7 位整数和 8 位小数。', 'Use nonnegative rates with up to 7 whole and 8 decimal digits.')
        self.status.configure(text=msg)

    def apply(self):
        key = self.key()
        fields = self.fields()
        if self.page.demo:
            self.rates[key] = parse_rates(fields)
        else:
            try:
                self.rates = store_rates(key, fields)
            except (sqlite3.Error, OSError, ValueError):
                self.status.configure(text=self.t('保存失败，请检查本地价格库。', 'Cannot save to local rate database.'))
                return
        self.initial = fields
        self.page.rates = self.rates
        self.calculate()
        self.status.configure(text=self.t('示例仅本次生效。' if self.page.demo else '已保存到本机。',
                                          'Demo only.' if self.page.demo else 'Saved locally.'))

    def discard_ok(self):
        if self.selected is None or self.fields() == self.initial:
            return True
        return messagebox.askokcancel('MCP PathLens', self.t('放弃尚未保存的单价？', 'Discard unsaved rates?'), parent=self.dialog)

    def close(self):
        if self.discard_ok():
            self.dialog.destroy()
            self.page.render()
