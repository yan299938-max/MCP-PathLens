"""Local usage dashboard. Scan only when the user opens this page or refreshes it."""

import queue
import threading
import tkinter as tk
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, ttk

from dashboard import clear, make_table, panel
from pathlens import write_text
from usage import demo_usage, scan_usage, usage_csv


class UsagePage:
    def __init__(self, app):
        self.app = app
        self.t = app.tr
        self.days = 7
        self.model = None
        self.data = None
        self.busy = False
        self.updated = ''
        self.demo = False
        self.day = None
        self.step = 1

    def mount(self, page):
        self.page = page
        self.render()

    def open(self):
        if not self.demo and self.data is None and not self.busy:
            self.refresh()
        elif self.day != date.today():
            self.render()

    def refresh(self):
        if self.busy or self.demo:
            return
        self.busy = True
        self.render()
        messages = queue.Queue()

        def run():
            try:
                messages.put(scan_usage())
            except Exception:
                messages.put(None)

        def receive():
            try:
                data = messages.get_nowait()
            except queue.Empty:
                self.app.root.after(80, receive)
                return
            self.busy = False
            if data is not None:
                self.data = data
                self.updated = datetime.now().strftime('%H:%M:%S')
            self.render()
            if data is None and not self.demo:
                self.status.configure(text=self.t('扫描失败，请检查日志目录权限。', 'Scan failed. Check log permissions.'))

        threading.Thread(target=run, daemon=True).start()
        self.app.root.after(80, receive)

    def switch(self):
        self.demo = not self.demo
        self.model = None
        self.render()
        self.open()

    def select_days(self, days):
        self.days = days
        self.render()

    def select_model(self, event):
        self.model = self.names[event.widget.current()]
        self.render()

    def render(self):
        app, t, c = self.app, self.t, self.app.colors
        page = self.page
        clear(page)
        self.day = date.today()
        data = demo_usage() if self.demo else self.data
        top = tk.Frame(page, bg=c['bg'])
        top.pack(fill='x', pady=(0, 12))
        title = t('Token 用量', 'Token usage') + (t('  ·  示例', '  ·  Demo') if self.demo else '')
        app.label(top, title, 18, bold=True).pack(side='left')
        refresh = app.button(top, t('刷新', 'Refresh'), self.refresh, True)
        refresh.pack(side='right')
        if self.busy or self.demo:
            refresh.configure(state='disabled', bg=c['soft'], disabledforeground=c['muted'])
        self.export = app.button(top, t('导出 CSV', 'Export CSV'), self.export_csv)
        self.export.pack(side='right', padx=9)
        toggle = t('返回本机', 'Local data') if self.demo else t('离线示例', 'Offline demo')
        app.button(top, toggle, self.switch).pack(side='right')
        controls = tk.Frame(page, bg=c['bg'])
        controls.pack(fill='x', pady=(0, 12))
        for n, title in [(1, t('今天', 'Today')), (7, t('近 7 天', '7 days')), (30, t('近 30 天', '30 days'))]:
            app.button(controls, title, lambda days=n: self.select_days(days), n == self.days).pack(side='left', padx=(0, 5))
        self.status = app.label(page, '', 9, 'muted')
        self.status.pack(side='bottom', fill='x', pady=(6, 0))
        if self.demo:
            note = t('模拟数据，仅用于体验筛选和图表。', 'Simulated data for preview only.')
        elif self.busy:
            note = t('正在读取本机 Codex 用量记录…', 'Reading local Codex usage…')
        elif data:
            note = t(f'{self.updated} 更新   ·   已读 {data.files} 份本机日志，跳过 {data.skipped} 项   ·   本机时间，按日志统计，非订阅额度。',
                     f'{self.updated}   ·   {data.files} local logs, {data.skipped} skipped   ·   Local time. Log usage only, excludes plan limits.')
        else:
            note = ''
        self.status.configure(text=note)
        self.export.configure(state='disabled')
        if not data or not data.buckets:
            frame = panel(app, page)
            frame.pack(fill='both', expand=True)
            hint = t('正在汇总…', 'Loading…') if self.busy else t('未找到 Codex 用量记录', 'No Codex usage records found')
            app.label(frame, hint, 13, bold=True).pack(pady=(54, 12))
            if not self.busy:
                app.label(frame, t('读取 Codex 主目录下的 sessions 与 archived_sessions。',
                                   'Reads sessions and archived_sessions in your Codex home.'), 10, 'muted').pack()
            return
        _, _, models = data.summarize(self.days, self.day)
        self.names = [None, *models]
        if self.model not in self.names:
            self.model = None
        labels = [t('全部模型', 'All models')] + [name or t('未知模型', 'Unknown') for name in models]
        picker = ttk.Combobox(controls, values=labels, state='readonly', width=30, font=('Microsoft YaHei UI', 10))
        picker.pack(side='right')
        picker.current(self.names.index(self.model))
        picker.bind('<<ComboboxSelected>>', self.select_model)
        app.label(controls, t('模型', 'Model'), 10, 'muted').pack(side='right', padx=10)
        totals, self.daily, self.models = data.summarize(self.days, self.day, self.model)
        if self.models and not self.demo and not self.busy:
            self.export.configure(state='normal')
        stats = tk.Frame(page, bg=c['bg'])
        stats.pack(fill='x', pady=(0, 12))
        rate = '—' if totals.cache_rate is None else f'{totals.cache_rate:.1%}'
        metrics = [(t('总用量', 'Total tokens'), f'{totals.total:,}', 'ink'),
                   (t('输入', 'Input'), f'{totals.inputs:,}', 'change'),
                   (t('输出', 'Output'), f'{totals.outputs:,}', 'ink'),
                   (t('缓存输入占比', 'Cached input share'), rate, 'ok')]
        for i, (title, value, color) in enumerate(metrics):
            stats.columnconfigure(i, weight=1, uniform='numbers')
            box = panel(app, stats)
            box.grid(row=0, column=i, sticky='ew', padx=(0, 10 if i < 3 else 0))
            app.label(box, title, 9, 'muted').pack(anchor='w', padx=14, pady=(9, 0))
            app.label(box, value, 16 if len(value) < 12 else 13, color, True).pack(anchor='w', padx=14, pady=(0, 9))
        body = tk.Frame(page, bg=c['bg'])
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=55, uniform='usage')
        body.rowconfigure(1, weight=45, uniform='usage')
        graph = panel(app, body)
        graph.grid(row=0, column=0, sticky='nsew', pady=(0, 10))
        heading = tk.Frame(graph, bg=c['card'])
        heading.pack(fill='x', padx=16, pady=(9, 0))
        app.label(heading, t('每日总用量', 'Daily tokens'), 11, bold=True).pack(side='left')
        self.readout = app.label(heading, '', 9, 'muted')
        self.readout.pack(side='right')
        self.summary = t(f'缓存输入 {totals.cached:,}   ·   推理输出 {totals.reasoning:,}',
                         f'Cached input {totals.cached:,}   ·   Reasoning output {totals.reasoning:,}')
        if totals.unknown_cache:
            self.summary = t('缓存明细不完整', 'Incomplete cache data')
        if totals.unclassified:
            self.summary += t(f'   ·   未分类 {totals.unclassified:,}', f'   ·   Unclassified {totals.unclassified:,}')
        self.readout.configure(text=self.summary)
        self.chart = tk.Canvas(graph, width=1, height=1, bg=c['card'], highlightthickness=0)
        self.chart.pack(fill='both', expand=True, padx=14, pady=(5, 7))
        self.chart.bind('<Configure>', self.draw)
        self.chart.bind('<Motion>', self.hover)
        self.chart.bind('<Leave>', lambda _: self.readout.configure(text=self.summary))
        bottom = panel(app, body)
        bottom.grid(row=1, column=0, sticky='nsew')
        columns = [('model', t('模型', 'Model'), 220), ('total', t('总用量', 'Tokens'), 122),
                   ('share', t('占比', 'Share'), 82), ('input', t('输入', 'Input'), 114),
                   ('output', t('输出', 'Output'), 103), ('cache', t('缓存输入占比', 'Cached %'), 116)]
        if not self.models:
            app.label(bottom, t('所选日期内没有用量记录。', 'No usage for the selected dates.'), 11, 'muted').pack(pady=25)
            return
        table = make_table(app, bottom, columns)
        table.configure(cursor='arrow')
        for name, row in self.models.items():
            rate = '—' if row.cache_rate is None else f'{row.cache_rate:.1%}'
            table.insert('', 'end', values=('  ' + (name or t('未知模型', 'Unknown')), f'{row.total:,}',
                         f'{row.total / totals.total:.1%}', f'{row.inputs:,}', f'{row.outputs:,}', rate))

    def draw(self, event):
        canvas, c = self.chart, self.app.colors
        canvas.delete('all')
        largest = max(row.total for row in self.daily.values()) or 1
        height = max(1, event.height - 36)
        step = max(1, (event.width - 75) / self.days)
        self.step = step
        for i in range(3):
            y = 9 + height * i / 2
            value = largest * (1 - i/2)
            text = f'{value/1e6:.1f}M' if value >= 1e6 else f'{value/1000:.1f}K' if value >= 1000 else f'{value:.0f}'
            canvas.create_text(52, y, text=text, fill=c['muted'], anchor='e', font=('Segoe UI', 9))
            canvas.create_line(60, y, event.width-6, y, fill=c['line'])
        half = min(step * .32, 38)
        for i, (day, row) in enumerate(self.daily.items()):
            x = 60 + step * (i + .5)
            if row.total:
                canvas.create_rectangle(x-half, height+9, x+half, height+9-max(2, height*row.total/largest),
                                        fill='#21b699' if self.app.dark else '#0a947f', outline='')
            if self.days <= 7 or i % 5 == 0 or i == self.days-1:
                canvas.create_text(x, height+24, text=day.strftime('%m/%d'), fill=c['muted'], font=('Segoe UI', 9))

    def hover(self, event):
        index = int((event.x-60) // self.step)
        if 0 <= index < self.days:
            day = list(self.daily)[index]
            row = self.daily[day]
            self.readout.configure(text=f'{day}    {row.total:,} Token   ·   ' + self.t(
                f'输入 {row.inputs:,}   输出 {row.outputs:,}', f'Input {row.inputs:,}   Output {row.outputs:,}'))
        else:
            self.readout.configure(text=self.summary)

    def export_csv(self):
        filename = filedialog.asksaveasfilename(parent=self.app.root, initialfile='pathlens-usage.csv',
                                                defaultextension='.csv', filetypes=[('CSV', '*.csv')])
        if filename:
            try:
                if Path(filename).suffix.lower() != '.csv':
                    raise ValueError
                write_text(Path(filename), usage_csv(self.daily, self.models))
                self.status.configure(text=self.t('已导出按日期、按模型两组汇总数据。', 'Exported daily and model summaries.'))
            except (OSError, ValueError):
                self.status.configure(text=self.t('请选择可写入的 CSV 文件。', 'Choose a writable CSV file.'))
