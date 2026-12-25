"""Client usage details and shared background scan for the dashboard."""

import ntpath
import queue
import sqlite3
import threading
import tkinter as tk
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from tkinter import filedialog, ttk

from dashboard import bind_open, clear, make_table, panel
from pathlens import digest, write_text
from clients import CLIENTS, scan_clients
from cost_dialog import CostDialog
from pricing import money, parse_rates, rate_key, store_rates, summarize_costs
from usage import demo_usage, usage_csv
from report_dialog import ReportDialog
from trends import show_trends


class UsagePage:
    def __init__(self, app):
        self.app = app
        self.t = app.tr
        self.days = 7
        self.by_hour = False
        self.group = 'model'
        self.project = None
        self.focus_day = None
        self.cells = {}
        self.cell = 1
        self.model = None
        self.data = None
        self.sources = {}
        self.client = 'Codex'
        self.rates = None
        self.busy = False
        self.failed = False
        self.updated = ''
        self.demo = False
        self.day = None
        self.step = 1

    @staticmethod
    def load_rates():
        try:
            return store_rates()
        except (sqlite3.Error, OSError, ValueError):
            return None

    def mount(self, page):
        self.page = page

    def open(self):
        if not self.demo and self.data is None and not self.busy:
            self.refresh()
        else:
            self.render_visible()

    def render_visible(self):
        if self.app.page == 'usage':
            self.render()
        elif self.app.page == 'home':
            self.app.home.render()

    def refresh(self):
        if self.busy or self.demo:
            return
        self.busy = True
        self.failed = False
        self.render_visible()
        messages = queue.Queue()

        def run():
            try:
                messages.put((scan_clients(), self.load_rates()))
            except Exception:
                messages.put((None, None))

        def receive():
            try:
                data, rates = messages.get_nowait()
            except queue.Empty:
                self.app.root.after(80, receive)
                return
            self.busy = False
            self.failed = data is None
            if data is not None:
                self.sources = data
                self.data = data[self.client]
                if not self.demo:
                    self.rates = rates
                self.updated = datetime.now().strftime('%m/%d %H:%M:%S')
            self.render_visible()
            self.app.tray.update()

        threading.Thread(target=run, daemon=True).start()
        self.app.root.after(80, receive)

    def switch(self):
        self.demo = not self.demo
        if self.demo:
            self.local_view = (self.client, self.model, self.project, self.focus_day, self.group, self.days, self.by_hour)
            self.client = 'Codex'
            self.model = self.project = self.focus_day = None
            self.group = 'model'
            self.rates = {rate_key('Codex', 'demo-' + name): parse_rates(prices) for name, prices in [
                ('flash', ('0.2', '0.05', '', '0.8')), ('coder', ('1', '0.25', '', '4')),
                ('reasoning', ('2', '0.5', '', '8'))]}
        else:
            (self.client, self.model, self.project, self.focus_day, self.group, self.days, self.by_hour) = self.local_view
            self.data = self.sources.get(self.client)
            self.rates = self.load_rates()
        self.open()

    def pick_client(self, event):
        self.select_client((*CLIENTS, 'All')[event.widget.current()])

    def select_client(self, client):
        if client == self.client:
            return
        if self.model is not None:
            if self.client == 'All':
                owner, _, name = self.model.partition(' / ')
                self.model = name if owner == client else None
            elif client == 'All':
                self.model = self.client + ' / ' + self.model
            else:
                self.model = None
        self.client = client
        self.data = self.sources.get(self.client)
        self.group = 'client' if client == 'All' else 'model'
        self.render()

    def select_days(self, days):
        self.days = days
        self.focus_day = None
        self.render()

    def select_model(self, event):
        self.model = self.names[event.widget.current()]
        self.render()

    def toggle_hours(self):
        self.by_hour = not self.by_hour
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
        self.report = app.button(top, t('使用报告', 'Report'), lambda: ReportDialog(self, data), True)
        self.report.pack(side='right', padx=9)
        self.cost = app.button(top, t('费用估算', 'Costs'), lambda: CostDialog(self))
        self.cost.pack(side='right')
        self.cost.configure(state='disabled')
        if not data or not data.buckets or self.busy:
            self.report.configure(state='disabled', bg=c['soft'], disabledforeground=c['muted'])
        controls = tk.Frame(page, bg=c['bg'])
        controls.pack(fill='x', pady=(0, 12))
        clients = (*CLIENTS, 'All')
        self.client_picker = ttk.Combobox(controls, width=13, state='readonly',
                                          values=(*CLIENTS, t('全部客户端', 'All clients')))
        self.client_picker.current(clients.index(self.client))
        self.client_picker.pack(side='left', padx=(0, 10))
        self.client_picker.bind('<<ComboboxSelected>>', self.pick_client)
        if self.demo or not self.sources or self.busy:
            self.client_picker.configure(state='disabled')
        for n, title in [(1, t('今天', 'Today')), (7, t('近 7 天', '7 days')), (30, t('近 30 天', '30 days')),
                         (365, t('近一年', '365 days'))]:
            app.button(controls, title, lambda days=n: self.select_days(days), n == self.days).pack(side='left', padx=(0, 5))
        self.status = app.label(page, '', 9, 'muted')
        self.status.pack(side='bottom', fill='x', pady=(6, 0))
        if self.demo:
            note = t('模拟数据，仅用于体验筛选和图表。', 'Simulated data for preview only.')
        elif self.busy:
            note = t('正在读取本机客户端用量记录…', 'Reading client usage locally…')
        elif self.failed:
            note = t('扫描失败，请检查日志目录权限。', 'Scan failed. Check log permissions.')
        elif self.rates is None:
            note = t('价格库读取失败，已暂停估算。请检查后按 F5 重试。', 'Rates unavailable. Estimates paused. Press F5 to retry.')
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
            hint = t('正在汇总…', 'Loading…') if self.busy else t('未找到可统计的用量记录', 'No recorded usage found')
            app.label(frame, hint, 13, bold=True).pack(pady=(54, 12))
            if not self.busy:
                app.label(frame, t('请查看上方客户端选项，或使用离线示例。',
                                   'Choose another client above or try the offline demo.'), 10, 'muted').pack()
            return
        if self.focus_day and (self.day - self.focus_day).days not in range(self.days):
            self.focus_day = None
        totals, self.daily, models = data.summarize(self.days, self.day, project=self.project)
        self.names = [None, *models]
        if self.model not in self.names:
            self.model = None
        labels = [t('全部模型', 'All models')] + [name or t('未知模型', 'Unknown') for name in models]
        picker = ttk.Combobox(controls, values=labels, state='readonly', width=22, font=('Microsoft YaHei UI', 10))
        picker.pack(side='right')
        picker.current(self.names.index(self.model))
        picker.bind('<<ComboboxSelected>>', self.select_model)
        app.label(controls, t('模型', 'Model'), 10, 'muted').pack(side='right', padx=10)
        if self.model is not None:
            totals, self.daily, models = data.summarize(self.days, self.day, self.model, project=self.project)
        span, end = (1, self.focus_day) if self.focus_day else (self.days, self.day)
        if self.focus_day:
            totals, self.export_days, self.models = data.summarize(span, end, self.model, project=self.project)
        else:
            self.export_days, self.models = self.daily, models
        if self.models and not self.demo and not self.busy:
            self.export.configure(state='normal')
        if self.models and not self.busy and self.rates is not None:
            self.cost.configure(state='normal')
        costs = summarize_costs(self.models, self.client, self.rates)
        subtotal = money(costs.subtotal)
        if self.models and not costs.estimates and self.rates is not None:
            subtotal = t('查看费用明细', 'Check costs')
        stats = tk.Frame(page, bg=c['bg'])
        stats.pack(fill='x', pady=(0, 12))
        rate = '—' if totals.cache_rate is None else f'{totals.cache_rate:.1%}'
        metrics = [(t('总用量', 'Total tokens'), f'{totals.total:,}', 'ink'),
                   (t('输入', 'Input'), f'{totals.inputs:,}', 'change'),
                   (t('输出', 'Output'), f'{totals.outputs:,}', 'ink'),
                   (t('缓存输入占比', 'Cached input'), rate, 'ok'),
                   (t('估算 · 覆盖 ', 'Est. · priced ') + costs.coverage, subtotal, 'change')]
        for i, (title, value, color) in enumerate(metrics):
            stats.columnconfigure(i, weight=1, uniform='numbers')
            box = panel(app, stats)
            box.grid(row=0, column=i, sticky='ew', padx=(0, 9 if i < len(metrics)-1 else 0))
            app.label(box, title, 9, 'muted').pack(anchor='w', padx=14, pady=(9, 0))
            app.label(box, value, 14 if len(value) < 12 else 11, color, True).pack(anchor='w', padx=10, pady=(0, 9))
        body = tk.Frame(page, bg=c['bg'])
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=1)
        chart_weight = 46 if self.days == 365 else 51
        body.rowconfigure(0, weight=chart_weight, uniform='usage')
        body.rowconfigure(1, weight=100-chart_weight, uniform='usage')
        graph = panel(app, body)
        graph.grid(row=0, column=0, sticky='nsew', pady=(0, 10))
        heading = tk.Frame(graph, bg=c['card'])
        heading.pack(fill='x', padx=16, pady=(9, 0))
        title = t('年度热力图', 'Activity') if self.days == 365 else t('每日总用量', 'Daily tokens')
        if self.by_hour:
            title = t('小时分布', 'Hourly tokens')
            self.activity = data.activity(self.export_days, self.model, self.project)
        if self.focus_day:
            title += '  ·  ' + self.focus_day.isoformat()
        app.label(heading, title, 11, bold=True).pack(side='left')
        toggle = app.button(heading, t('按日期', 'By date') if self.by_hour else t('按小时', 'By hour'), self.toggle_hours)
        toggle.configure(pady=2, padx=9)
        toggle.pack(side='left', padx=10)
        trends = app.button(heading, t('趋势与预测', 'Trends'), lambda: show_trends(self, data), True)
        trends.configure(pady=2, padx=9)
        trends.pack(side='left')
        self.readout = app.label(heading, '', 9, 'muted')
        self.readout.pack(side='right')
        self.summary = t(f'缓存输入 {totals.cached:,}   ·   推理输出 {totals.reasoning:,}',
                         f'Cached input {totals.cached:,}   ·   Reasoning output {totals.reasoning:,}')
        if totals.unknown_cache:
            self.summary = t('缓存明细不完整', 'Incomplete cache data')
        if totals.unclassified:
            self.summary += t(f'   ·   未分类 {totals.unclassified:,}', f'   ·   Unclassified {totals.unclassified:,}')
        if self.by_hour:
            a = self.activity
            self.summary = t(f'最长连续 {a.streak} 天   ·   凌晨 0–6 时有记录 {a.nights} 天',
                             f'Longest streak: {a.streak} days   ·   00–06 activity: {a.nights} days')
        self.readout.configure(text=self.summary)
        self.chart = tk.Canvas(graph, width=1, height=1, bg=c['card'], highlightthickness=0)
        self.chart.pack(fill='both', expand=True, padx=14, pady=(5, 7))
        self.chart.bind('<Configure>', self.draw)
        self.chart.bind('<Motion>', self.hover)
        self.chart.bind('<Leave>', lambda _: self.readout.configure(text=self.summary))
        if not self.by_hour:
            self.chart.bind('<Button-1>', self.pick_day)
            self.chart.configure(cursor='hand2')
        bottom = panel(app, body)
        bottom.grid(row=1, column=0, sticky='nsew')
        tabs = tk.Frame(bottom, bg=c['card'])
        tabs.pack(fill='x', padx=16, pady=(6, 0))
        groups = {'model': t('模型', 'Models'), 'project': t('项目', 'Projects'), 'session': t('会话', 'Sessions')}
        if self.client == 'All':
            groups = {'client': t('客户端', 'Clients'), **groups}
        elif self.group == 'client':
            self.group = 'model'
        for key, label in groups.items():
            button = app.button(tabs, label, lambda group=key: self.select_group(group), self.group == key)
            button.configure(pady=3)
            button.pack(side='left', padx=(0, 6))
        if self.project is not None or self.focus_day:
            reset = app.button(tabs, t('清除筛选', 'Reset'), self.reset_scope)
            reset.configure(pady=3)
            reset.pack(side='right')
        if self.project is not None:
            label = self.project_label(self.project)
            app.label(tabs, label[:25], 9, 'muted').pack(side='left', padx=6)
        elif self.group == 'project':
            app.label(tabs, t('点击项目查看会话', 'Select a project to see sessions'), 9, 'muted').pack(side='left', padx=6)
        columns = [('name', groups[self.group], 230), ('total', t('总用量', 'Tokens'), 118),
                   ('share', t('占比', 'Share'), 72), ('input', t('输入', 'Input'), 113),
                   ('output', t('输出', 'Output'), 98), ('cache', t('缓存输入占比', 'Cached %'), 115)]
        self.table = make_table(app, bottom, columns)
        if not self.models:
            self.table.insert('', 'end', values=(t('所选日期内没有用量记录。', 'No usage for these dates.'),))
            return
        self.table.configure(cursor='hand2' if self.group in ('client', 'project') else 'arrow')
        groups = self.models
        if self.group != 'model':
            _, _, groups = data.summarize(span, end, self.model, self.group, self.project)
        self.group_keys = list(groups)
        labels = [self.project_label(name) for name in groups] if self.group == 'project' else []
        frequencies = Counter(labels)
        for i, (name, row) in enumerate(groups.items()):
            if self.group == 'session':
                label = data.started[name].strftime('%m/%d %H:%M') + '  ·  ' + digest(name)[:7]
            elif self.group == 'project':
                label = labels[i]
                if frequencies[label] > 1:
                    label += ' · ' + digest(name)[:6]
            else:
                label = name or t('未知模型', 'Unknown')
            rate = '—' if row.cache_rate is None else f'{row.cache_rate:.1%}'
            self.table.insert('', 'end', iid=str(i), values=('  ' + label, f'{row.total:,}',
                              f'{row.total / totals.total:.1%}', f'{row.inputs:,}', f'{row.outputs:,}', rate))
        if self.group == 'project':
            bind_open(self.table, self.open_project)
        elif self.group == 'client':
            bind_open(self.table, lambda index: self.select_client(self.group_keys[index]))

    def project_label(self, directory):
        return ntpath.basename(directory) or directory or self.t('未知项目', 'Unknown project')

    def select_group(self, group):
        if group == 'project':
            self.project = None
        self.group = group
        self.render()

    def open_project(self, index):
        self.project = self.group_keys[index]
        self.select_group('session')

    def reset_scope(self):
        self.project = None
        self.focus_day = None
        self.render()

    def pick_day(self, event):
        day = self.hit_day(event)
        if day is not None:
            self.focus_day = None if day == self.focus_day else day
            self.render()

    def hit_day(self, event):
        if self.days == 365:
            return self.cells.get((int((event.x - 36) // self.cell), int((event.y - 23) // self.cell)))
        index = int((event.x-60) // self.step)
        if 0 <= index < len(self.daily):
            return list(self.daily)[index]
        return None

    def draw_year(self, event):
        c, canvas = self.app.colors, self.chart
        start = next(iter(self.daily))
        origin = start - timedelta(days=start.weekday())
        width = (event.width - 45) / 53
        self.cell = size = max(3, min(width, (event.height - 47) / 7))
        self.cells = {}
        palette = [c['soft'], '#bceada', '#70d4b1', '#21ab89', '#006b58']
        if self.app.dark:
            palette = [c['soft'], '#15514f', '#13786a', '#18b48f', '#72efc1']
        active = sorted(row.total for row in self.daily.values() if row.total)
        thresholds = [active[int(len(active)*p)] for p in (.25, .5, .75)] if active else []
        for i, label in enumerate(self.t(('一', '四', '日'), ('M', 'T', 'S'))):
            canvas.create_text(16, 23+(3*i+.5)*size, text=label, fill=c['muted'], font=('Microsoft YaHei UI', 8))
        legend_y = event.height - 10
        canvas.create_text(36, legend_y, anchor='w', fill=c['muted'], font=('Microsoft YaHei UI', 9),
                           text=self.t(f'有记录的天数 {len(active)}   ·   点击日期查看当天明细',
                                       f'{len(active)} active days   ·   Select a day to inspect usage'))
        legend_x = event.width - 120
        for i, color in enumerate(palette):
            x = legend_x + i * 15
            canvas.create_rectangle(x, legend_y-6, x+12, legend_y+6, fill=color, outline='')
        for x, title in [(legend_x-24, self.t('少', 'Less')), (legend_x+97, self.t('多', 'More'))]:
            canvas.create_text(x, legend_y, text=title, fill=c['muted'], font=('Microsoft YaHei UI', 9))
        for day, row in self.daily.items():
            col, weekday = divmod((day-origin).days, 7)
            self.cells[col, weekday] = day
            x, y = 36+col*size, 23+weekday*size
            if day.day == 1 and col < 52:
                canvas.create_text(x, 10, text=self.t(f'{day.month}月', day.strftime('%b')),
                                   fill=c['muted'], anchor='w', font=('Microsoft YaHei UI', 8))
            level = 1 + sum(row.total > limit for limit in thresholds) if row.total else 0
            canvas.create_rectangle(x, y, x+size-2, y+size-2, fill=palette[level],
                                    outline=c['ink'] if day == self.focus_day else '', width=2)

    def draw(self, event):
        canvas, c = self.chart, self.app.colors
        canvas.delete('all')
        if self.days == 365 and not self.by_hour:
            self.draw_year(event)
            return
        values = self.activity.hours if self.by_hour else [row.total for row in self.daily.values()]
        largest = max(values) or 1
        height = max(1, event.height - 36)
        step = max(1, (event.width - 75) / len(values))
        self.step = step
        for i in range(3):
            y = 9 + height * i / 2
            value = largest * (1 - i/2)
            text = f'{value/1e6:.1f}M' if value >= 1e6 else f'{value/1000:.1f}K' if value >= 1000 else f'{value:.0f}'
            canvas.create_text(52, y, text=text, fill=c['muted'], anchor='e', font=('Segoe UI', 9))
            canvas.create_line(60, y, event.width-6, y, fill=c['line'])
        half = min(step * .32, 38)
        days = list(self.daily)
        for i, value in enumerate(values):
            x = 60 + step * (i + .5)
            if self.by_hour:
                color = ('#9073df', '#0a947f', '#db9233', '#de7369')[i // 6]
                label = f'{i:02}:00' if i % 3 == 0 else ''
            else:
                color = c['change'] if days[i] == self.focus_day else '#0a947f'
                label = days[i].strftime('%m/%d') if self.days <= 7 or i % 5 == 0 or i == self.days-1 else ''
            if value:
                canvas.create_rectangle(x-half, height+9, x+half, height+9-max(2, height*value/largest),
                                        fill=color, outline='')
            if label:
                canvas.create_text(x, height+24, text=label, fill=c['muted'], font=('Segoe UI', 9))

    def hover(self, event):
        if self.by_hour:
            hour = int((event.x-60) // self.step)
            text = self.summary
            if 0 <= hour < 24:
                text = f'{hour:02}:00–{hour+1:02}:00    {self.activity.hours[hour]:,} Token'
            self.readout.configure(text=text)
            return
        day = self.hit_day(event)
        if day is not None:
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
                write_text(Path(filename), usage_csv(self.export_days, self.models, self.rates, self.client))
                self.status.configure(text=self.t('已导出按日期、按模型两组汇总数据。', 'Exported daily and model summaries.'))
            except (OSError, ValueError):
                self.status.configure(text=self.t('请选择可写入的 CSV 文件。', 'Choose a writable CSV file.'))
