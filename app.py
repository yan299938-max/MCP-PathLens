"""MCP PathLens desktop application."""

import ctypes
import json
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from bench_window import BenchPage
from home import Home, parse_budget
from pricing import money
from settings import parse_exchange, show_settings
from design import brand_image, rounded
from updates import Updates
from tray import Tray
from usage_page import UsagePage
from dashboard import attach_scrollbar, render_dashboard, render_history
from pathlens import (
    EN_STATES, HISTORY_LIMIT, STATES, VERSION, Check, ConfigError, Service, compare,
    data_dir, default_config, read_history, report, rule, save_baseline, scan, snapshot, write_text,
)

FONT = 'Microsoft YaHei UI'
LIGHT = dict(bg='#f1f5f8', card='#ffffff', ink='#14283b', muted='#50657b', line='#d6e0e8',
             soft='#eaf0f5', active='#dbf3ed', ok='#006f60', error='#b6382b', review='#955300',
             skip='#61738a', change='#335ab4')
DARK = dict(bg='#101822', card='#192433', ink='#edf5ff', muted='#b0c2d7', line='#31435a',
            soft='#26374c', active='#184742', ok='#73e5c3', error='#ff978c', review='#ffd28c',
            skip='#b0c2d7', change='#96bdff')


def demo():
    command = r'C:\Tools\browser\v1\bridge.exe'
    old = [Service('browser', [Check('command', 'file', command)]),
           Service('local-notes', [Check('command', 'file', r'C:\Tools\notes.exe')])]
    current = [Service('browser', [Check('command', 'missing', command)]),
               Service('local-notes', [Check('command', 'file', r'C:\Tools\notes.exe')]),
               Service('docs', [Check('command', 'variable', r'%TOOLS%\docs.exe')]),
               Service('remote', [Check('url', 'remote')])]
    return current, snapshot(old)


class App:
    def __init__(self, root):
        self.root = root
        self.source = default_config().absolute()
        self.simulated = False
        self.preferences = data_dir() / 'preferences.json'
        try:
            prefs = json.loads(self.preferences.read_text(encoding='utf-8'))
        except (ValueError, OSError, RecursionError):
            prefs = {}
        self.english = isinstance(prefs, dict) and prefs.get('english') is True
        self.dark = isinstance(prefs, dict) and prefs.get('dark') is True
        if not isinstance(prefs, dict):
            prefs = {}
        try:
            self.exchange = parse_exchange(prefs.get('exchange'))
            self.subscription = parse_budget(prefs.get('subscription'))
        except (TypeError, ValueError):
            self.exchange = self.subscription = None
        self.filter = 'all'
        self.selected_time = None
        self.query = tk.StringVar()
        self.scale = root.winfo_fpixels('1i') / 96
        width = min(int(1200 * self.scale), root.winfo_screenwidth() - 40)
        height = min(int(790 * self.scale), root.winfo_screenheight() - 90)
        root.geometry(f'{width}x{height}')
        root.minsize(min(round(1030*self.scale), width), min(round(640*self.scale), height))
        icon = Path(__file__).with_name('pathlens.ico')
        if os.name == 'nt' and icon.exists():
            root.iconbitmap(default=str(icon))
        self.style = ttk.Style(root)
        self.style.theme_use('clam')
        self.page = 'home'
        self.bench = BenchPage(self)
        self.usage = UsagePage(self)
        self.home = Home(self, prefs)
        self.tray = Tray(self, icon)
        self.updates = Updates(self, prefs)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.build()
        self.query.trace_add('write', lambda *_: self.populate())
        root.bind('<F5>', self.refresh_page)
        root.bind('<Control-f>', self.find_service)
        self.home.watch_date()

    def tr(self, zh, en):
        return en if self.english else zh

    def money(self, value):
        return money(value, self.exchange)

    def label(self, parent, text, size=10, color='ink', bold=False):
        return tk.Label(parent, text=text, bg=parent['bg'], fg=self.colors[color], anchor='w',
                        font=(FONT, size, 'bold' if bold else 'normal'), bd=0)

    def button(self, parent, text, command, primary=False):
        c = self.colors
        button = tk.Button(parent, text=text, command=command, bg='#007565' if primary else c['soft'],
                         fg='white' if primary else c['ink'], activebackground=c['active'],
                         activeforeground=c['ink'], relief='flat', bd=0, cursor='hand2',
                         padx=13, pady=8, font=(FONT, 10, 'bold'), disabledforeground=c['muted'])
        return rounded(button, 8)

    def text_box(self, parent):
        c = self.colors
        box = tk.Text(parent, bg=c['card'], bd=0, highlightthickness=0, wrap='word',
                      fg=c['ink'], padx=20, pady=12, font=(FONT, 10), spacing3=5,
                      width=1, height=1, cursor='xterm')
        box.pack(fill='both', expand=True)
        attach_scrollbar(box)
        return box

    def appearance(self, setting):
        if setting == 'dark':
            self.dark = not self.dark
        else:
            self.english = not self.english
        self.save_preferences()
        selected = self.table.selection()
        selected_name = self.services[int(selected[0])].name if selected and selected[0].isdigit() else None
        self.build()
        if selected_name is not None:
            self.reselect = selected_name
            self.populate()

    def save_preferences(self):
        try:
            write_text(self.preferences, json.dumps({'dark': self.dark, 'english': self.english,
                       'exchange': str(self.exchange or ''), 'subscription': str(self.subscription or ''),
                       'check_updates': self.updates.auto, 'last_check': self.updates.checked,
                       'budget': str(self.home.budget or ''), 'auto_refresh': self.home.auto}))
        except OSError:
            messagebox.showwarning('MCP PathLens', self.tr('本次偏好仅在当前窗口生效。',
                                                           'Preferences apply to this window only.'))

    def build(self):
        root = self.root
        for widget in root.winfo_children():
            widget.destroy()
        c = self.colors = DARK if self.dark else LIGHT
        self.states = EN_STATES if self.english else STATES
        t = self.tr
        root.configure(bg=c['bg'])
        self.root.title('MCP PathLens')
        self.pages = {}
        self.nav = {}
        self.titles = {'home': t('用量首页', 'Dashboard'), 'usage': t('Token 用量', 'Token usage'),
                       'overview': t('环境概览', 'MCP overview'),
                       'services': t('路径诊断', 'Diagnostics'),
                       'history': t('基准历史', 'Baselines'), 'bench': t('API 测速', 'API benchmark')}
        rail = tk.Frame(root, bg='#101e30', width=round(190*self.scale))
        rail.pack(side='left', fill='y')
        rail.pack_propagate(False)
        brand = tk.Frame(rail, bg=rail['bg'])
        brand.pack(fill='x', padx=17, pady=(18, 14))
        self.logo = brand_image(round(37 * self.scale))
        mark = tk.Label(brand, image=self.logo, bg=rail['bg'], bd=0)
        mark.pack(side='left', padx=(0, 7))
        tk.Label(brand, text='PathLens', bg=rail['bg'], fg='white', font=('Segoe UI', 17, 'bold')).pack(side='left')
        self.rail_note(rail, t('工作区', 'WORKSPACE'))
        icons = {'home': '\ue80f', 'overview': '\ue9f9', 'services': '\ue9d9', 'history': '\ue81c', 'bench': '\ue945'}
        icons['usage'] = '\ue9d2'
        for name, title in self.titles.items():
            self.nav[name] = self.rail_action(rail, icons[name], title, lambda page=name: self.navigate(page))
        tk.Frame(rail, bg='#294050', height=1).pack(fill='x', padx=18, pady=10)
        self.toggle = self.rail_action(rail, '\ue768', '', self.switch)
        bottom = tk.Frame(rail, bg=rail['bg'])
        bottom.pack(side='bottom', fill='x', pady=(0, 8))
        self.rail_action(bottom, chr(0xe713), t('设置', 'Settings'), lambda: show_settings(self))
        if os.name == 'nt':
            self.rail_action(bottom, '\ue921', t('收起到托盘', 'Hide to tray'), self.tray.hide)
        self.update_link = self.rail_action(bottom, chr(0xe895), t('版本更新', 'Updates'), self.updates.open)
        self.updates.refresh()
        self.rail_action(bottom, '\ue708' if self.dark else '\ue790',
                         t('浅色模式', 'Light mode') if self.dark else t('深色模式', 'Dark mode'),
                         lambda: self.appearance('dark'))
        self.rail_action(bottom, '\ue774', t('English', '简体中文'), lambda: self.appearance('english'))
        self.rail_note(bottom, 'MCP PathLens   v' + VERSION)
        self.workspace = tk.Frame(root, bg=c['bg'])
        self.workspace.pack(fill='both', expand=True)
        self.pages['home'] = tk.Frame(self.workspace, bg=c['bg'], padx=21, pady=15)
        self.pages['bench'] = tk.Frame(self.workspace, bg=c['bg'])
        self.bench.mount(self.pages['bench'])
        self.pages['usage'] = tk.Frame(self.workspace, bg=c['bg'], padx=22, pady=14)
        self.usage.mount(self.pages['usage'])
        self.config_area = tk.Frame(self.workspace, bg=c['bg'])
        row = tk.Frame(self.config_area, bg=c['bg'], padx=26, pady=19)
        row.pack(fill='x')
        self.refresh = self.button(row, t('重新检查', 'Rescan'), self.reload, True)
        self.refresh.pack(side='right')
        self.button(row, t('选择配置', 'Open config'), self.choose).pack(side='right', padx=10)
        self.heading = self.label(row, '', 18, bold=True)
        self.heading.pack(fill='x')
        self.location = self.label(row, '', 10, 'muted')
        self.location.pack(fill='x', pady=(4, 0))
        self.location.bind('<Configure>', self.fit_location)
        for page in ('overview', 'services', 'history'):
            self.pages[page] = tk.Frame(self.config_area, bg=c['bg'], padx=24, pady=2)
        foot = tk.Frame(self.config_area, bg=c['card'], padx=24, pady=14)
        foot.pack(side='bottom', fill='x')
        self.export = self.button(foot, t('预览脱敏报告', 'Redacted report'), self.preview, True)
        self.export.pack(side='right')
        self.save = self.button(foot, t('保存为基准', 'Save baseline'), self.set_baseline)
        self.save.pack(side='right', padx=10)
        self.label(foot, t('对比基准', 'Compare with'), 10, 'muted').pack(side='left')
        self.style.configure('TCombobox', padding=6, arrowsize=15, background=c['soft'],
                             arrowcolor=c['ink'], bordercolor=c['line'])
        self.style.map('TCombobox', fieldbackground=[('disabled', c['soft']), ('readonly', c['soft'])],
                       selectbackground=[('disabled', c['soft']), ('readonly', c['soft'])],
                       foreground=[('disabled', c['muted']), ('readonly', c['ink'])],
                       selectforeground=[('disabled', c['muted']), ('readonly', c['ink'])])
        self.baseline = ttk.Combobox(foot, state='readonly', font=(FONT, 10), width=29)
        self.baseline.pack(side='left', padx=12)
        self.baseline.bind('<<ComboboxSelected>>', self.select_history)

        body = self.pages['services']
        self.summary = tk.Frame(body, bg=c['bg'])
        self.summary.pack(fill='x')
        panel = tk.Frame(body, bg=c['bg'])
        panel.pack(fill='both', expand=True, pady=(16, 0))
        panel.columnconfigure(0, weight=42, uniform='panel')
        panel.columnconfigure(1, weight=58, uniform='panel')
        panel.rowconfigure(0, weight=1)
        left, right = [tk.Frame(panel, bg=c['card'], highlightthickness=1,
                               highlightbackground=c['line']) for _ in range(2)]
        left.grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        right.grid(row=0, column=1, sticky='nsew', padx=(8, 0))
        self.list_title = self.label(left, '', 11, bold=True)
        self.list_title.pack(fill='x', padx=16, pady=12)
        self.detail_title = self.label(right, '', 11, bold=True)
        self.detail_title.pack(fill='x', padx=18, pady=12)
        searchbar = tk.Frame(left, bg=c['soft'], padx=10, pady=6)
        searchbar.pack(fill='x', padx=12, pady=(0, 10))
        self.label(searchbar, t('搜索', 'Search'), 9, 'muted').pack(side='left')
        self.search = tk.Entry(searchbar, relief='flat', bg=c['soft'], fg=c['ink'], width=8,
                               insertbackground=c['ink'], font=(FONT, 10), textvariable=self.query)
        self.search.pack(side='left', fill='x', expand=True, padx=8)
        clear = self.label(searchbar, '×', 12, 'muted')
        clear.configure(cursor='hand2')
        clear.pack(side='right')
        clear.bind('<Button-1>', lambda _: self.query.set(''))
        self.search.bind('<Escape>', lambda _: self.query.set(''))
        for parent in (left, right):
            tk.Frame(parent, bg=c['line'], height=1).pack(fill='x')
        self.style.configure('Vertical.TScrollbar', background=c['line'], troughcolor=c['card'],
                             arrowcolor=c['muted'], lightcolor=c['line'], darkcolor=c['line'], borderwidth=0)
        self.style.configure('Treeview', background=c['card'], fieldbackground=c['card'], borderwidth=0,
                             lightcolor=c['card'], darkcolor=c['card'], bordercolor=c['card'],
                             font=(FONT, 10), rowheight=round(42*self.scale), foreground=c['ink'])
        self.style.map('Treeview', background=[('selected', c['active'])], foreground=[('selected', c['ink'])])
        self.table = ttk.Treeview(left, columns=('name', 'status'), show='', selectmode='browse')
        self.table.column('name', width=145, minwidth=65)
        self.table.column('status', anchor='center', width=round(108*self.scale), stretch=False)
        self.table.pack(fill='both', expand=True)
        attach_scrollbar(self.table)
        for state in STATES:
            self.table.tag_configure(state, foreground=c[state])
        self.table.bind('<<TreeviewSelect>>', self.describe)
        self.detail = self.text_box(right)
        for name in (*STATES, 'ink', 'change'):
            self.detail.tag_configure(name, foreground=c[name], font=(FONT, 11, 'bold'), spacing1=5)
        self.detail.tag_configure('value', foreground=c['muted'], font=('Consolas', 10))
        self.detail.tag_configure('note', foreground=c['muted'], spacing3=10)
        self.reload()
        self.navigate(self.page)

    def rail_note(self, parent, text):
        tk.Label(parent, text=text, bg=parent['bg'], fg='#91aaba', font=(FONT, 9)).pack(anchor='w', padx=21, pady=8)

    def rail_action(self, parent, icon, title, command):
        row = rounded(tk.Frame(parent, bg=parent['bg'], cursor='hand2'), 8)
        row.pack(fill='x', padx=10, pady=2)
        glyph = tk.Label(row, text=icon, font=('Segoe MDL2 Assets', 13), bg=row['bg'], fg='#afc6d5')
        glyph.pack(side='left', padx=(12, 6))
        button = tk.Button(row, text=title, bg=row['bg'], fg='#dbe9f0', command=command,
                           activebackground='#194a50', activeforeground='white', relief='flat', bd=0,
                           anchor='w', font=(FONT, 10, 'bold'), padx=6, pady=5, cursor='hand2')
        button.pack(side='left', fill='x', expand=True)
        glyph.bind('<Button-1>', lambda _: command())
        return button

    def busy_indicator(self, busy):
        self.nav['bench'].configure(text=self.titles['bench'] + ('  •' if busy else ''))

    def close(self):
        if self.bench.running and not messagebox.askokcancel('MCP PathLens', self.tr(
                '测速进行中，停止并退出？', 'Stop the benchmark and exit?')):
            return
        if self.bench.discard_ok(closing=True):
            self.tray.stop()
            self.bench.close()
            self.root.destroy()

    def refresh_page(self, event=None):
        if self.page in ('home', 'usage'):
            self.usage.refresh()
        elif self.page != 'bench':
            self.reload()

    def find_service(self, event=None):
        if self.page not in ('bench', 'usage', 'home'):
            self.navigate('services')
            self.search.focus_set()

    def navigate(self, page):
        self.page = page
        for key, button in self.nav.items():
            selected = key == page
            bg = '#194746' if selected else '#101e30'
            button.master.configure(bg=bg)
            for part in button.master.winfo_children():
                part.configure(bg=bg, fg='#87f4d9' if selected else '#d0dfeb')
            self.pages[key].pack_forget()
        if page in ('bench', 'usage', 'home'):
            self.config_area.pack_forget()
            if page in ('usage', 'home'):
                self.usage.open()
        else:
            self.config_area.pack(fill='both', expand=True)
            self.heading.configure(text=self.titles[page] + (self.tr('  ·  示例', '  ·  Demo') if self.simulated else ''))
        self.pages[page].pack(fill='both', expand=True, pady=(0, 14))
        self.root.title('MCP PathLens  ·  ' + self.titles[page])

    def fit_location(self, event=None):
        text = self.tr('模拟数据 · 更新后的路径变化', 'Sample data · Changes after an update') if self.simulated else str(self.source)
        width = self.location.winfo_width()
        font = self.location['font']
        def measure(value):
            return self.root.tk.call('font', 'measure', font, value)
        if width > 30 and measure(text) > width:
            while text and measure('…' + text) > width:
                text = text[1:]
            text = '…' + text
        self.location.configure(text=text)

    def drill(self, state, service=None):
        self.query.set('')
        self.reselect = service
        self.show_filter(state)
        self.navigate('services')

    def open_snapshot(self, index):
        self.baseline.current(index)
        self.select_history(True)
        self.drill('change')

    def choose(self):
        filename = filedialog.askopenfilename(title=self.tr('选择 Codex 配置', 'Open Codex config'), filetypes=[('TOML', '*.toml')])
        if filename:
            self.source = Path(filename)
            self.simulated = False
            self.reset()

    def switch(self):
        if self.page in ('bench', 'usage', 'home'):
            self.navigate('overview')
        self.simulated = not self.simulated
        self.reset()

    def reset(self):
        self.selected_time = None
        self.filter = 'all'
        self.query.set('')
        self.reload()

    def reload(self):
        t = self.tr
        self.reselect = None
        if self.table.selection() and self.table.selection()[0].isdigit():
            self.reselect = self.services[int(self.table.selection()[0])].name
        self.error = ''
        self.history = []
        self.history_error = False
        self.toggle.configure(text=t('返回配置', 'Back to config') if self.simulated else t('MCP 示例', 'MCP demo'))
        if self.simulated:
            self.services, previous = demo()
            self.history = [{'time': 'demo', 'items': previous},
                            {'time': 'demo2', 'items': snapshot([self.services[1], self.services[3],
                                                               Service('legacy', [Check('url', 'remote')])])}]
        else:
            try:
                self.services = scan(self.source, self.english)
            except ConfigError as exc:
                self.services = []
                self.error = str(exc)
            try:
                self.history = read_history(self.source)
            except ConfigError:
                self.history_error = True
        choices = [f"#{len(self.history)-i:02}   {e['time'][:19].replace('T', ' ')}"
                   for i, e in enumerate(self.history)]
        if self.simulated:
            choices = [t('示例 · 上次更新前', 'Demo · Before update'),
                       t('示例 · 初次安装时', 'Demo · First install')]
        if not choices:
            choices = [t('历史文件不可读', 'History unavailable') if self.history_error else
                       t('未设置基准', 'No baseline')]
        self.baseline.configure(values=choices)
        index = next((i for i, e in enumerate(self.history) if e['time'] == self.selected_time), 0)
        self.baseline.current(index)
        self.save.configure(state='disabled' if self.error or self.simulated or self.history_error else 'normal')
        self.export.configure(state='disabled' if self.error else 'normal')
        self.fit_location()
        self.heading.configure(text=self.titles[self.page] + (t('  ·  示例', '  ·  Demo') if self.simulated else ''))
        self.select_history()

    def select_history(self, event=None):
        entry = self.history[self.baseline.current()] if self.history else None
        if event is not None:
            self.selected_time = entry['time'] if entry else None
        self.previous = entry['items'] if entry and not self.error else None
        self.changes, self.removed = compare(self.services, self.previous, self.english)
        self.show_filter(self.filter)
        render_dashboard(self)
        render_history(self)

    def show_filter(self, key):
        self.filter = key
        t = self.tr
        c = self.colors
        for widget in self.summary.winfo_children():
            widget.destroy()
        stats = [('all', t('全部服务', 'All services'), len(self.services))]
        for state in ('ok', 'error', 'review', 'skip'):
            stats.append((state, self.states[state], sum(s.state == state for s in self.services)))
        stats.append(('change', t('新增及变化 / 移除', 'New + Δ / removed'),
                      f'{len(self.changes)} / {self.removed}' if self.previous is not None else '—'))
        for index, (state, title, number) in enumerate(stats):
            self.summary.columnconfigure(index, weight=1, uniform='stats')
            active = key == state
            cell = tk.Frame(self.summary, bg=c['active' if active else 'card'], pady=9,
                            highlightthickness=1, highlightbackground=c['ok' if active else 'line'])
            cell.grid(row=0, column=index, sticky='ew', padx=(0, 8 if index < 5 else 0))
            self.label(cell, title, 9, 'muted').pack()
            self.label(cell, '—' if self.error else str(number), 17,
                       'ink' if state == 'all' else state, True).pack()
            for widget in [cell, *cell.winfo_children()]:
                widget.configure(cursor='hand2')
                widget.bind('<Button-1>', lambda _, choice=state: self.show_filter(choice))
        self.populate()

    def populate(self):
        self.table.delete(*self.table.get_children())
        query = self.query.get().strip().casefold()
        order = sorted(enumerate(self.services), key=lambda pair: list(STATES).index(pair[1].state))
        for i, service in order:
            changed = service.name in self.changes
            if self.filter == 'change' and not changed:
                continue
            if self.filter in STATES and service.state != self.filter:
                continue
            name = ' '.join(service.name.split())
            row = f'  S{i+1:02}   {name}'
            if query not in row.casefold():
                continue
            status = self.states[service.state] + ('  Δ' if changed else '')
            self.table.insert('', 'end', iid=str(i), tags=(service.state,), values=(row, status))
        if self.filter == 'change' and not query and self.removed:
            self.table.insert('', 'end', iid='removed', tags=('skip',),
                              values=('  ' + self.tr('已移除的服务', 'Removed services'), str(self.removed)))
        rows = self.table.get_children()
        self.list_title.configure(text=self.tr('服务列表', 'Services') + f'  /  {len(rows)}')
        if rows:
            target = next((row for row in rows if row.isdigit() and
                           self.services[int(row)].name == self.reselect), rows[0])
            self.table.selection_set(target)
            self.table.see(target)
        self.reselect = None
        self.describe()

    def describe(self, event=None):
        t = self.tr
        view = self.detail
        view.configure(state='normal')
        view.delete('1.0', 'end')
        selection = self.table.selection()
        self.detail_title.configure(text=t('检查详情', 'Details'))
        if not selection:
            note = t('没有匹配的服务，请调整筛选或搜索条件。', 'No matches. Adjust the filter or search.')
            if not self.services:
                note = t('当前文件没有声明 MCP 服务。', 'No MCP services in this file.')
            if self.filter == 'change' and self.previous is None:
                note = t('请先保存一个基准。', 'Save a baseline to start comparing.')
            elif self.filter == 'change' and not self.changes and not self.removed:
                note = t('与所选基准一致。', 'No changes since the selected baseline.')
            view.insert('end', self.error or note, 'ink')
        elif selection[0] == 'removed':
            view.insert('end', t(f'已移除 {self.removed} 个服务', f'{self.removed} services removed'), 'ink')
            view.insert('end', t('\n基准仅保存服务名的指纹，无法还原旧名称。',
                                 '\nOnly fingerprints are stored. Previous names cannot be recovered.'), 'note')
        else:
            i = int(selection[0])
            service = self.services[i]
            self.detail_title.configure(text=t('检查详情', 'Details') + f'  /  S{i+1:02}')
            view.insert('end', service.name + '    ', 'ink')
            view.insert('end', self.states[service.state] + '\n', service.state)
            if service.name in self.changes:
                view.insert('end', t('Δ  相比基准\n', 'Δ  Since baseline\n'), 'change')
                for line in self.changes[service.name]:
                    view.insert('end', line + '\n')
            for check in service.checks:
                text, note = rule(check.code, self.english)
                view.insert('end', f'{check.field}   ·   {text}\n', check.severity)
                if check.value:
                    view.insert('end', check.value + '\n', 'value')
                view.insert('end', note + '\n', 'note')
            view.insert('end', t('仅检查当前文件和本地路径，未启动服务或测试网络。',
                                 'Local paths only. No services started or endpoints tested.'), 'note')
        view.configure(state='disabled')

    def set_baseline(self):
        t = self.tr
        if not messagebox.askokcancel(t('保存为基准', 'Save baseline'),
                t(f'按配置保留最近 {HISTORY_LIMIT} 次检查的状态、指纹和保存时间。',
                  f'Keep the last {HISTORY_LIMIT} manual snapshots per file with states, fingerprints and time.')):
            return
        try:
            fresh = scan(self.source, self.english)
            if fresh != self.services:
                self.reload()
                messagebox.showinfo('MCP PathLens', t('检查结果刚刚发生变化，请核对后重新保存。',
                                                     'Results changed. Review the new scan before saving.'))
                return
            save_baseline(self.source, fresh)
        except (OSError, ConfigError):
            messagebox.showerror(t('保存失败', 'Save failed'), t('请检查基准文件及目录权限。', 'Check history and folder permissions.'))
            return
        self.reset()

    def preview(self):
        t = self.tr
        content = report(self.services, self.previous, self.english)
        if self.simulated:
            content = t('【模拟示例】\n\n', '[Demo]\n\n') + content
        dialog = tk.Toplevel(self.root, bg=self.colors['bg'])
        dialog.title(t('脱敏报告', 'Redacted report') + ' · MCP PathLens')
        dialog.geometry('690x540')
        dialog.transient(self.root)
        dialog.grab_set()
        self.label(dialog, t('报告包含所有服务，省略服务名、路径、地址和参数值。',
                             'All services included. Names, paths, URLs and values omitted.'), 10, 'muted').pack(pady=12)
        footer = tk.Frame(dialog, bg=self.colors['bg'])
        footer.pack(side='bottom', fill='x', padx=16, pady=12)
        self.button(footer, t('保存 Markdown', 'Save Markdown'),
                    lambda: self.export_file(dialog, content), True).pack(side='right')
        self.button(footer, t('关闭', 'Close'), dialog.destroy).pack(side='right', padx=10)
        box = self.text_box(dialog)
        box.insert('end', content)
        box.configure(state='disabled')

    def export_file(self, parent, content):
        t = self.tr
        filename = filedialog.asksaveasfilename(parent=parent, title=t('保存脱敏报告', 'Save report'),
                    initialfile='mcp-pathlens.md', defaultextension='.md', filetypes=[('Markdown', '*.md')])
        if filename:
            target = Path(filename)
            try:
                if target.suffix.lower() != '.md' or target.resolve() == self.source.resolve():
                    messagebox.showerror(t('请选择其他文件', 'Choose a different file'),
                                         t('请保存到独立的 .md 文件。', 'Save to a separate .md file.'), parent=parent)
                    return
                write_text(target, content)
                parent.destroy()
            except OSError:
                messagebox.showerror(t('导出失败', 'Export failed'),
                                     t('无法写入所选位置，请更换目录。', 'Choose a writable folder.'), parent=parent)


if __name__ == '__main__':
    if sys.platform == 'win32':
        ctypes.windll.user32.SetProcessDPIAware()
    window = tk.Tk()
    App(window)
    window.mainloop()
