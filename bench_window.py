"""Embedded benchmark page. All network operations run off the Tk thread."""

import queue
import sqlite3
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from benchmark import BenchError, Result, csv_report, history, list_models, normalize_url, run_batch, valid_model
from dashboard import attach_scrollbar
from pathlens import write_text


class BenchPage:
    def __init__(self, app):
        self.app = app
        self.t = app.tr
        self.window = w = app.root
        self.stop = threading.Event()
        self.messages = queue.Queue()
        self.rows = []
        self.running = False
        self.saved = False
        self.endpoint = ''
        self.address = tk.StringVar(w)
        self.key = tk.StringVar(w)
        self.models = tk.StringVar(w)
        self.usage = tk.BooleanVar(w, True)
        self.modern = tk.BooleanVar(w, False)
        self.rounds = tk.StringVar(w, '1')
        self.options = tk.StringVar(w)
        self.address.trace_add('write', self.address_changed)
        self.model_ids = ()

    def mount(self, w):
        app = self.app
        c = app.colors
        t = self.t
        top = tk.Frame(w, bg=c['bg'], padx=24, pady=18)
        top.pack(fill='x')
        app.label(top, t('API 测速', 'API benchmark'), 18, bold=True).pack(side='left')
        app.label(top, 'OpenAI Chat Completions  /  SSE', 10, 'muted').pack(side='left', padx=16)
        self.archive = app.button(top, t('测速历史', 'Endpoint history'), self.load_history)
        self.archive.pack(side='right')
        self.example = app.button(top, t('离线示例', 'Offline demo'), self.demo)
        self.example.pack(side='right', padx=10)
        form = tk.Frame(w, bg=c['card'], padx=22, pady=12)
        form.pack(fill='x', padx=20, pady=(0, 0))
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)
        self.inputs = []

        def field(row, column, title, variable, secret=False):
            app.label(form, title, 10, 'muted').grid(row=row, column=column, padx=(0, 8), sticky='w')
            entry = tk.Entry(form, textvariable=variable, show='*' if secret else '', width=14,
                             relief='flat', bg=c['soft'], fg=c['ink'], insertbackground=c['ink'],
                             font=('Consolas', 11), exportselection=False)
            entry.grid(row=row, column=column+1, sticky='ew', ipady=6, padx=(0, 12), pady=4)
            self.inputs.append(entry)
            return entry

        self.url_input = field(0, 0, t('接口地址', 'Base URL'), self.address)
        field(0, 2, 'API Key', self.key, True)
        field(1, 0, t('模型 ID', 'Model IDs'), self.models)
        app.label(form, t('添加模型', 'Add model'), 10, 'muted').grid(row=1, column=2, sticky='w', padx=(0, 8))
        self.choices = ttk.Combobox(form, state='readonly', textvariable=self.options, width=14)
        self.choices.grid(row=1, column=3, padx=(0, 12), sticky='ew')
        self.choices.bind('<<ComboboxSelected>>', self.add_model)
        self.fetch = app.button(form, t('获取模型', 'Fetch models'), lambda: self.start(True))
        self.fetch.grid(row=0, column=4, rowspan=2)
        app.label(form, t('地址包含 /v1 或服务商指定前缀。多个模型用逗号分隔。切换页面保留密钥，退出程序时清除。',
                          'Enter the base URL including /v1 if required. Separate model IDs with commas. Key stays in memory.'),
                  9, 'muted').grid(row=2, column=0, columnspan=5, sticky='w', pady=(3, 0))
        self.choices.configure(values=self.model_ids)
        controls = tk.Frame(w, bg=c['bg'])
        controls.pack(fill='x', padx=20, pady=12)
        app.label(controls, t('每个模型测试次数', 'Runs per model')).pack(side='left')
        self.repeat = ttk.Combobox(controls, values=('1', '3', '5'), textvariable=self.rounds,
                                   state='readonly', width=3)
        self.repeat.pack(side='left', padx=10)
        self.include = tk.Checkbutton(controls, variable=self.usage, bg=c['bg'], fg=c['ink'],
                                      activebackground=c['bg'], activeforeground=c['ink'],
                                      selectcolor=c['card'], text=t('请求 Token 用量', 'Request token usage'),
                                      font=('Microsoft YaHei UI', 10))
        self.include.pack(side='left')
        self.limit = tk.Checkbutton(controls, variable=self.modern, bg=c['bg'], fg=c['ink'],
                                    activebackground=c['bg'], activeforeground=c['ink'],
                                    selectcolor=c['card'], text='max_completion_tokens', font=('Consolas', 10))
        self.limit.pack(side='left', padx=6)
        self.go = app.button(controls, t('开始测速', 'Run test'), lambda: self.start(False), True)
        self.go.pack(side='right')
        self.cancel = app.button(controls, t('停止', 'Stop'), self.cancel_run)
        self.cancel.pack(side='right', padx=10)
        self.status = app.label(w, '', 10, 'muted')
        self.status.pack(fill='x', padx=22, pady=(0, 10))
        footer = tk.Frame(w, bg=c['card'], padx=20, pady=12)
        footer.pack(side='bottom', fill='x')
        self.export = app.button(footer, t('导出 CSV', 'Export CSV'), self.export_csv)
        self.export.pack(side='right')
        self.save = app.button(footer, t('保存结果', 'Save results'), self.save_results, True)
        self.save.pack(side='right', padx=10)
        app.label(footer, t('保存与导出包含模型名，省略地址、密钥及回复正文。',
                            'Saves model IDs and metrics only. No URL, key or response text.'), 9, 'muted').pack(side='left')
        self.detail = app.label(w, '', 10, 'muted')
        self.detail.configure(wraplength=760, justify='left')
        self.detail.pack(side='bottom', fill='x', padx=22, pady=12)
        panel = tk.Frame(w, bg=c['card'])
        panel.pack(fill='both', expand=True, padx=20)
        app.style.configure('Bench.Treeview.Heading', background=c['soft'], foreground=c['ink'],
                            font=('Microsoft YaHei UI', 9, 'bold'), padding=8, relief='flat')
        app.style.map('Bench.Treeview.Heading', background=[('active', c['active'])])
        columns = [('model', t('模型', 'Model'), 200), ('success', t('成功 / 次数', 'Success'), 95),
                   ('first', t('首字 (s)', 'First text (s)'), 104), ('total', t('总耗时 (s)', 'Total (s)'), 100),
                   ('rate', 'Token/s', 99), ('bar', t('首字延迟对比', 'First text delay'), 155)]
        self.table = ttk.Treeview(panel, columns=[k for k, _, _ in columns], show='headings',
                                  style='Bench.Treeview', selectmode='browse')
        for name, title, width in columns:
            self.table.heading(name, text=title)
            self.table.column(name, width=width, minwidth=70, anchor='w' if name in ('model', 'bar') else 'center')
        self.table.pack(fill='both', expand=True)
        attach_scrollbar(self.table)
        self.table.tag_configure('error', foreground=c['error'])
        self.table.tag_configure('ok', foreground=c['ok'])
        self.table.bind('<<TreeviewSelect>>', self.describe)
        self.status.configure(text=t('填写接口地址和模型 ID，或先获取模型再从下拉框添加。',
                                     'Enter a base URL and model IDs, or fetch models and add them from the list.'))
        if self.rows and not self.endpoint:
            self.demo()
        elif self.rows:
            self.draw()
            self.status.configure(text=t('已保存的测速记录' if self.saved else '本次测速结果',
                                         'Saved measurements' if self.saved else 'Current results'))
        else:
            self.describe()
        if self.running:
            self.status.configure(text=t('请求进行中…', 'Request in progress…'))
        self.busy(self.running)

    def address_changed(self, *_):
        self.options.set('')
        self.model_ids = ()
        self.choices.configure(values=())
        if self.key.get():
            self.key.set('')
        if self.rows and self.endpoint:
            self.status.configure(text=self.t('下方为之前的结果，保存时仍归入原地址。',
                                              'Previous results are still associated with the original endpoint.'))

    def close(self):
        self.stop.set()
        self.key.set('')

    def cancel_run(self):
        self.stop.set()
        self.status.configure(text=self.t('正在停止，等待当前网络读取结束…', 'Stopping after the current network read…'))

    def add_model(self, event):
        names = self.names()
        if self.options.get() not in names:
            names.append(self.options.get())
        self.models.set(', '.join(names))
        self.options.set('')

    def names(self):
        fields = self.models.get().replace('，', ',').split(',')
        return list(dict.fromkeys(s.strip() for s in fields if s.strip()))

    def busy(self, active):
        self.running = active
        self.app.busy_indicator(active)
        state = 'disabled' if active else 'normal'
        for item in [*self.inputs, self.fetch, self.archive, self.include, self.limit, self.go, self.example]:
            item.configure(state=state)
        for item in (self.choices, self.repeat):
            item.configure(state='disabled' if active else 'readonly')
        self.cancel.configure(state='normal' if active else 'disabled')
        self.save.configure(state='normal' if self.rows and not active and not self.saved else 'disabled')
        self.save.configure(bg=self.app.colors['soft'] if self.save['state'] == 'disabled' else '#007565',
                            disabledforeground=self.app.colors['muted'])
        self.export.configure(state='normal' if self.rows and self.endpoint and not active else 'disabled')

    def demo(self):
        if not self.discard_ok():
            return
        self.saved = True
        self.endpoint = ''
        label = self.t('模拟数据', 'Simulated')
        self.rows = [
            (label, Result('demo-flash', 3, 3, 0.36, 1.24, 63.7, '')),
            (label, Result('demo-standard', 3, 3, 0.81, 2.1, 37.6, '')),
            (label, Result('demo-reasoning', 2, 3, 1.42, 4.8, None, 'HTTP 429')),
            (label, Result('demo-restricted', 0, 3, None, None, None, 'HTTP 403')),
        ]
        self.status.configure(text=self.t('离线示例 · 模拟数据，选择红色行查看失败原因。',
                                          'Offline demo · Simulated data. Select a red row for error details.'))
        self.draw()
        self.busy(False)

    def discard_ok(self, closing=False):
        if not self.rows or self.saved:
            return True
        prompt = (self.t('放弃未保存的测速结果并退出？', 'Discard unsaved benchmark results and exit?')
                  if closing else self.t('替换当前未保存的测速结果？', 'Replace the unsaved results?'))
        return messagebox.askokcancel('MCP PathLens', prompt, parent=self.window)

    def start(self, fetch):
        t = self.t
        try:
            base = normalize_url(self.address.get())
        except BenchError:
            self.invalid_url()
            return
        names = self.names()
        rounds = int(self.rounds.get())
        key = self.key.get().strip()
        usage = self.usage.get()
        modern = self.modern.get()
        self.total = len(names) * rounds
        if not fetch:
            if not 1 <= len(names) <= 8 or not all(map(valid_model, names)) or key in names:
                self.status.configure(text=t('请填写 1 至 8 个模型 ID，以逗号分隔。', 'Enter 1 to 8 comma-separated model IDs.'))
                return
            if not messagebox.askokcancel(t('确认测速', 'Confirm benchmark'),
                    t(f'向 {base} 发送 {self.total} 次请求，每次要求输出 1 到 40，最多 128 Token。服务商可能计费。',
                      f'Send {self.total} requests to {base} to list 1–40, up to 128 tokens each. Provider charges may apply.'),
                    parent=self.window):
                return
            if not self.discard_ok():
                return
            self.endpoint = base
            self.rows = []
            self.saved = False
            self.draw()
        self.busy(True)
        self.stop.clear()
        self.status.configure(text=t('正在获取模型…', 'Fetching models…') if fetch else t('正在测速…', 'Running…'))
        messages = self.messages
        stop = self.stop

        def worker():
            try:
                if fetch:
                    messages.put(('models', list_models(base, key)))
                else:
                    run_batch(base, key, names, rounds, stop, usage,
                              lambda r: messages.put(('result', r)), modern)
            except BenchError as exc:
                messages.put(('error', str(exc)))
            except Exception:
                # Do not expose request headers, response bodies or URLs in UI errors.
                messages.put(('error', 'connection'))
            finally:
                messages.put(('done', fetch))

        threading.Thread(target=worker, daemon=True).start()
        self.window.after(70, self.poll)

    def poll(self):
        t = self.t
        while not self.messages.empty():
            kind, value = self.messages.get_nowait()
            if kind == 'done':
                self.busy(False)
                if self.stop.is_set():
                    self.status.configure(text=t('已停止，保留已完成的结果。', 'Stopped. Completed results retained.'))
                return
            if kind == 'models':
                self.model_ids = value
                self.choices.configure(values=value)
                self.status.configure(text=t(f'已获取 {len(value)} 个模型，从“添加模型”中选择。',
                                             f'{len(value)} models available. Use Add model to select.'))
            elif kind == 'error':
                self.status.configure(text=self.explain(value))
            elif kind == 'result':
                stamp = datetime.now().isoformat(timespec='seconds', sep=' ')
                self.rows = [row for row in self.rows if row[1].model != value.model]
                self.rows.append((stamp, value))
                count = sum(r.attempts for _, r in self.rows)
                self.status.configure(text=t(f'已测 {count} / {self.total}    ·    成功请求的中位数，按首字延迟排序',
                                             f'{count} / {self.total} tested    ·    Medians of successful requests, sorted by first text'))
                self.rows.sort(key=lambda row: row[1].first if row[1].first is not None else float('inf'))
                self.draw()
        self.window.after(70, self.poll)

    def draw(self):
        self.table.delete(*self.table.get_children())
        longest = max((r.first or 0 for _, r in self.rows), default=0)
        for i, (_, r) in enumerate(self.rows):
            values = ['—' if x is None else f'{x:.3f}' for x in (r.first, r.total, r.rate)]
            bar = '█' * max(1, round(9 * r.first / longest)) if r.first and longest else '—'
            self.table.insert('', 'end', iid=str(i), tags=('error' if r.error else 'ok',),
                              values=(r.model, f'{r.successes} / {r.attempts}', *values, bar))
        if self.rows:
            self.table.selection_set('0')
        self.describe()

    def explain(self, error):
        t = self.t
        tips = {
            'HTTP 401': t('请检查密钥', 'Check the key'), 'HTTP 403': t('请检查权限', 'Check access'),
            'HTTP 404': t('核对接口地址和模型 ID', 'Check the URL and model ID'),
            'HTTP 429': t('请检查限流或额度', 'Check quota or rate limits'),
            'HTTP 400': t('检查模型参数，或关闭请求用量后重试', 'Check model options or retry without usage'),
            'empty': t('未收到可见文字，请检查流式接口兼容性', 'No visible text. Check SSE support.'),
            'connection': t('连接失败或超时', 'Connection failed or timed out'),
            'format': t('响应格式不兼容', 'Unsupported response format'),
            'size': t('响应超过 2 MiB', 'Response exceeds 2 MiB'),
            'stream': t('服务端返回流式错误', 'Stream error'),
            'key': t('密钥格式有误', 'Invalid key format'),
            'incomplete': t('响应中途断开', 'Incomplete stream'),
            'timeout': t('响应超时', 'Response timed out'),
        }
        return error + '  ' + tips.get(error.split(', ')[0], '')

    def describe(self, event=None):
        selection = self.table.selection()
        text = self.t('首字按首次可见文字计时。Token/s 为接口报告的输出用量除以请求总耗时，缺失时显示 —。',
                      'First text excludes empty deltas. Token/s uses reported completion tokens over total time. — means unavailable.')
        if selection:
            stamp, result = self.rows[int(selection[0])]
            text = f'{stamp}    {result.model}\n' + (self.explain(result.error) if result.error else text)
        self.detail.configure(text=text)

    def invalid_url(self):
        self.status.configure(text=self.t('请使用 HTTPS 地址或本机 HTTP 地址，去掉查询参数和凭据。',
                                          'Use HTTPS or loopback HTTP without credentials or query parameters.'))

    def save_results(self):
        try:
            history(self.endpoint, self.rows)
        except (OSError, sqlite3.Error):
            self.status.configure(text=self.t('历史保存失败，可导出 CSV。', 'History unavailable. Export CSV instead.'))
            return
        self.saved = True
        self.busy(False)
        self.status.configure(text=self.t('已保存到本机，每个接口保留最近 100 条模型结果。',
                                          'Saved locally. History retains 100 results per endpoint.'))

    def load_history(self):
        try:
            endpoint = normalize_url(self.address.get())
            rows = history(endpoint)
        except BenchError:
            self.invalid_url()
            return
        except (OSError, sqlite3.Error):
            self.status.configure(text=self.t('读取历史失败。', 'History unavailable.'))
            return
        if not rows:
            self.status.configure(text=self.t('这个地址还没有测速历史。', 'No history for this endpoint.'))
            return
        if not self.discard_ok():
            return
        self.rows = rows
        self.endpoint = endpoint
        self.saved = True
        self.draw()
        self.busy(False)
        self.status.configure(text=self.t('历史结果 · 选择一行查看时间和错误信息。',
                                          'History · Select a row for timestamp and errors.'))

    def export_csv(self):
        filename = filedialog.asksaveasfilename(parent=self.window, initialfile='pathlens-results.csv',
                                                defaultextension='.csv', filetypes=[('CSV', '*.csv')])
        if filename:
            try:
                if Path(filename).suffix.lower() != '.csv':
                    raise ValueError
                write_text(Path(filename), csv_report(self.rows))
                self.status.configure(text=self.t('CSV 导出完成。', 'CSV exported.'))
            except (OSError, ValueError):
                self.status.configure(text=self.t('请选择可写入的 CSV 文件。', 'Choose a writable CSV file.'))
