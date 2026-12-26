"""Interactive local cost calculator for the usage dashboard's current selection."""

import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from dashboard import make_table, panel
from pricing import (BUILTIN, PRICE_DATE, builtin_rates, model_rates, parse_rates,
                     quantities, rate_key, reference_name, scaled_fields, store_rates, suggested_template,
                     summarize_costs)


class CostDialog:
    def __init__(self, page, *, month=None, today=None):
        self.page = page
        self.app = app = page.app
        self.t = t = app.tr
        self.models = page.models if month is None else month
        self.client = page.client if month is None else 'All'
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
        dates = list(page.export_days) if month is None else [today.replace(day=1), today]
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
                                   t('Token 覆盖率', 'Tokens priced'), t('缓存净节省', 'Net cache savings'))):
            cards.columnconfigure(i, weight=1, uniform='columns')
            box = panel(app, cards)
            box.grid(row=0, column=i, sticky='ew', padx=(0, 10 if i < 3 else 0))
            app.label(box, title, 9, 'muted').pack(anchor='w', padx=12, pady=(7, 0))
            label = app.label(box, '', 15, 'ok' if i == 0 else 'ink', True)
            label.pack(anchor='w', padx=12, pady=(0, 7))
            self.values.append(label)
        form = panel(app, main)
        form.pack(side='bottom', fill='x', pady=(10, 0))
        self.name = app.label(form, '', 10, bold=True)
        self.name.pack(fill='x', padx=14, pady=(10, 2))
        templates = tk.Frame(form, bg=c['card'])
        templates.pack(fill='x', padx=14, pady=5)
        app.label(templates, t('参考模型', 'Reference'), 9, 'muted').pack(side='left')
        self.template = ttk.Combobox(templates, values=sorted(BUILTIN), state='readonly', width=32)
        self.template.pack(side='left', padx=8)
        app.label(templates, t('渠道倍率 ×', 'Multiplier ×'), 9, 'muted').pack(side='left')
        self.factor = tk.StringVar(w, '1')
        tk.Entry(templates, textvariable=self.factor, width=8, bg=c['soft'], fg=c['ink'],
                 insertbackground=c['ink'], relief='flat').pack(side='left', padx=8, ipady=5)
        app.button(templates, t('填入参考价', 'Fill rates'), self.fill_rates).pack(side='left')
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
        first = 0
        if month is not None:
            priced = summarize_costs(month, self.client, self.rates).estimates
            first = next((i for i, name in enumerate(self.names) if name not in priced), 0)
        self.table.selection_set(str(first))
        self.table.see(str(first))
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
        self.load_fields()

    def load_fields(self):
        match = reference_name(self.client, self.selected)
        suggestion = suggested_template(self.selected) if not match else None
        self.template.set(match or suggestion or '')
        self.factor.set('1')
        title = self.selected or self.t('未知模型', 'Unknown model')
        if self.key() in self.rates:
            title += self.t(' · 示例价', ' · Demo') if self.page.demo else self.t(' · 自定义', ' · Custom')
        elif match:
            title += self.t(' · 内置参考价 ', ' · Reference rates ') + PRICE_DATE
        elif suggestion:
            title += self.t(' · 候选参考价，需确认', ' · Suggested only, review first')
        self.name.configure(text=title)
        self.loading = True
        rates = model_rates(self.client, self.selected, self.rates) or (None,)*4
        self.initial = [format(v, 'f') if v is not None else '' for v in rates]
        for field, value in zip(self.inputs, self.initial):
            field.set(value)
        self.loading = False
        self.calculate()

    def fill_rates(self):
        model = self.template.get()
        if model not in BUILTIN:
            self.status.configure(text=self.t('请先选择参考模型。', 'Choose a reference model first.'))
            return
        try:
            fields = scaled_fields(model, self.factor.get().strip())
        except ValueError:
            self.status.configure(text=self.t('倍率需为非负数字，最多 3 位整数和 6 位小数。',
                                              'Use a nonnegative multiplier with up to 3 whole and 6 decimal digits.'))
            return
        self.loading = True
        for field, value in zip(self.inputs, fields):
            field.set(value)
        self.loading = False
        self.calculate()

    def fields(self):
        return [field.get().strip() for field in self.inputs]

    def calculate(self, *_):
        if self.loading:
            return
        t = self.t
        money = self.app.money
        fields = self.fields()
        try:
            draft = parse_rates(fields)
        except ValueError:
            draft = None
        changed = fields != self.initial
        can_save = changed and draft is not None
        self.save.configure(state='normal' if can_save else 'disabled',
                            bg='#007565' if can_save else self.app.colors['soft'],
                            disabledforeground=self.app.colors['muted'])
        preview = dict(self.rates)
        restoring = not any(fields) and not self.page.demo
        if restoring:
            preview.pop(self.key(), None)
        else:
            preview[self.key()] = draft
        summary = summarize_costs(self.models, self.client, preview)
        for i, (name, row) in enumerate(self.models.items()):
            result = summary.estimates.get(name)
            if result:
                if rate_key(self.client, name) in self.rates:
                    state = t('示例价', 'Demo') if self.page.demo else t('自定义', 'Custom')
                else:
                    state = t('内置参考价', 'Reference')
            elif row.unknown_cache or row.unclassified:
                state = t('用量明细不全', 'Incomplete usage')
            elif suggested_template(name) and not builtin_rates(self.client, name):
                state = t('待确认参考价', 'Review match')
            else:
                state = t('缺少单价', 'Missing rates')
            if name == self.selected:
                for j, n in enumerate(quantities(row)):
                    count = '—' if row.unknown_cache and j < 3 else f'{n:,}'
                    self.details[j].configure(text=count + '  ·  ' + money(result.amounts[j] if result else None))
                if draft is None:
                    state = t('单价格式有误', 'Invalid rates')
                elif changed:
                    state = t('预览 · 未保存', 'Preview · unsaved')
            self.table.item(str(i), values=('  ' + (name or t('未知模型', 'Unknown')), f'{row.total:,}',
                                           money(result.total if result else None), state))
        coverage = f'{len(summary.estimates)} / {len(self.models)}'
        for label, text in zip(self.values, [money(summary.subtotal), coverage, summary.coverage, money(summary.savings)]):
            label.configure(text=text)
        msg = t('仅合计已计价模型。净节省以全部输入按普通价计算为基准。',
                'Priced models only. Savings compare with full-rate input.')
        if draft is None:
            msg = t('请输入非负数字，最多 7 位整数和 8 位小数。', 'Use nonnegative rates with up to 7 whole and 8 decimal digits.')
        elif restoring and builtin_rates(self.client, self.selected):
            msg = t('保存后恢复内置参考价。', 'Save to restore reference rates.')
        elif summary.total_tokens > summary.priced_tokens:
            missing = summary.total_tokens - summary.priced_tokens
            msg = t(f'小计未包含 {missing:,} Token。请检查单价和用量明细。',
                    f'{missing:,} tokens excluded. Check rates and usage details.')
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
        self.page.rates = self.rates
        self.load_fields()
        self.status.configure(text=self.t('示例仅本次生效。' if self.page.demo else '已保存到本机。',
                                          'Demo only.' if self.page.demo else 'Saved locally.'))

    def discard_ok(self):
        if self.selected is None or self.fields() == self.initial:
            return True
        return messagebox.askokcancel('MCP PathLens', self.t('放弃尚未保存的单价？', 'Discard unsaved rates?'), parent=self.dialog)

    def close(self):
        if self.discard_ok():
            self.dialog.destroy()
            self.page.render_visible()
