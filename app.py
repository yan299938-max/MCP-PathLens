"""MCP PathLens desktop application."""

import ctypes
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from pathlens import (
    RULES, STATES, VERSION, Check, ConfigError, Service, compare, default_config,
    read_baseline, report, save_baseline, scan, snapshot, write_text,
)

INK = '#152940'
MUTED = '#536b80'
TEAL = '#007565'
LINE = '#d9e3e9'
BG = '#f1f5f8'
WHITE = '#ffffff'
COLORS = {'error': '#b33727', 'review': '#965409', 'ok': TEAL, 'skip': MUTED}
FONT = 'Microsoft YaHei UI'


def demo():
    command = r'C:\Tools\browser\v1\bridge.exe'
    old = [Service('browser', [Check('command', 'file', command)]),
           Service('local-notes', [Check('command', 'file', r'C:\Tools\notes.exe')])]
    current = [Service('browser', [Check('command', 'missing', command)]),
               Service('local-notes', [Check('command', 'file', r'C:\Tools\notes.exe')]),
               Service('docs', [Check('command', 'variable', r'%TOOLS%\docs.exe')]),
               Service('remote', [Check('url', 'remote')])]
    return current, snapshot(old)


def label(parent, text, size=10, color=INK, bold=False, **kwargs):
    return tk.Label(parent, text=text, bg=parent['bg'], fg=color, anchor='w',
                    font=(FONT, size, 'bold' if bold else 'normal'), bd=0, **kwargs)


def button(parent, text, command, primary=False):
    return tk.Button(parent, text=text, command=command, bg=TEAL if primary else '#eaf0f4',
                     fg=WHITE if primary else INK, activebackground='#cde8e1',
                     activeforeground=INK, relief='flat', bd=0, cursor='hand2',
                     padx=16, pady=8, font=(FONT, 10, 'bold'))


def card(parent):
    return tk.Frame(parent, bg=WHITE, highlightthickness=1, highlightbackground=LINE)


def attach_scrollbar(widget):
    bar = ttk.Scrollbar(widget.master, command=widget.yview)

    def update(start, end):
        bar.set(start, end)
        if float(start) <= 0 and float(end) >= 1:
            bar.pack_forget()
        elif not bar.winfo_manager():
            bar.pack(side='right', fill='y', before=widget)

    widget.configure(yscrollcommand=update)


def text_box(parent):
    box = tk.Text(parent, bg=WHITE, bd=0, highlightthickness=0, wrap='char',
                  fg=INK, padx=20, pady=14, font=(FONT, 10), spacing3=5,
                  width=1, height=1, cursor='xterm')
    box.pack(fill='both', expand=True)
    attach_scrollbar(box)
    return box


class App:
    def __init__(self, root):
        self.root = root
        self.source = default_config().absolute()
        self.simulated = False
        root.title('MCP PathLens  ·  Codex 路径检查')
        root.configure(bg=BG)
        icon = Path(__file__).with_name('pathlens.ico')
        if os.name == 'nt' and icon.exists():
            root.iconbitmap(default=str(icon))
        scale = root.winfo_fpixels('1i') / 96
        root.geometry(f'{min(int(1020*scale),root.winfo_screenwidth()-40)}x{min(int(720*scale),root.winfo_screenheight()-90)}')
        root.minsize(780, 540)
        bar = tk.Frame(root, bg=WHITE, padx=26, pady=16)
        bar.pack(fill='x')
        mark = tk.Canvas(bar, width=38, height=38, bg=TEAL, highlightthickness=0)
        mark.create_oval(8, 7, 25, 24, outline=WHITE, width=3)
        mark.create_line(23, 22, 31, 30, width=4, fill='#8ff5cb')
        mark.create_line(12, 16, 16, 19, 22, 12, fill=WHITE, width=2)
        mark.pack(side='left', padx=(0, 12))
        label(bar, 'MCP PathLens', 15, bold=True).pack(side='left')
        label(bar, 'v' + VERSION, 9, MUTED).pack(side='left', padx=10)
        self.refresh = button(bar, '重新检查', self.reload, True)
        self.refresh.pack(side='right')
        button(bar, '选择配置', self.choose).pack(side='right', padx=10)
        self.toggle = button(bar, '查看示例', self.switch)
        self.toggle.pack(side='right')

        foot = tk.Frame(root, bg=WHITE, padx=26, pady=14)
        foot.pack(side='bottom', fill='x')
        self.export = button(foot, '预览脱敏报告', self.preview, True)
        self.export.pack(side='right')
        self.save = button(foot, '保存为基准', self.set_baseline)
        self.save.pack(side='right', padx=10)
        self.baseline = label(foot, '', 10, MUTED)
        self.baseline.pack(side='left')

        body = tk.Frame(root, bg=BG, padx=26, pady=18)
        body.pack(fill='both', expand=True)
        self.heading = label(body, '', 16, bold=True)
        self.heading.pack(fill='x')
        self.location = label(body, '', 10, MUTED)
        self.location.pack(fill='x', pady=(3, 14))
        self.summary = tk.Frame(body, bg=INK, padx=6, pady=13)
        self.summary.pack(fill='x')
        panel = tk.Frame(body, bg=BG)
        panel.pack(fill='both', expand=True, pady=(16, 0))
        panel.columnconfigure(0, weight=41, uniform='panel')
        panel.columnconfigure(1, weight=59, uniform='panel')
        panel.rowconfigure(0, weight=1)
        left = card(panel)
        left.grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        right = card(panel)
        right.grid(row=0, column=1, sticky='nsew', padx=(8, 0))
        self.list_title = label(left, '', 11, bold=True)
        self.list_title.pack(fill='x', padx=16, pady=12)
        self.detail_title = label(right, '检查详情', 11, bold=True)
        self.detail_title.pack(fill='x', padx=18, pady=12)
        for parent in (left, right):
            tk.Frame(parent, bg=LINE, height=1).pack(fill='x')
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('Treeview', background=WHITE, fieldbackground=WHITE, borderwidth=0,
                        font=(FONT, 10), rowheight=round(40*scale), foreground=INK)
        style.map('Treeview', background=[('selected', '#e5eef8')], foreground=[('selected', INK)])
        self.table = ttk.Treeview(left, columns=('name', 'status'), show='', selectmode='browse')
        self.table.column('name', width=145, minwidth=75)
        self.table.column('status', anchor='center', width=round(102*scale), stretch=False)
        self.table.pack(fill='both', expand=True)
        attach_scrollbar(self.table)
        for state, color in COLORS.items():
            self.table.tag_configure(state, foreground=color)
        self.table.bind('<<TreeviewSelect>>', self.describe)
        self.detail = text_box(right)
        for name, color in {**COLORS, 'title': INK, 'change': '#2358a1'}.items():
            self.detail.tag_configure(name, foreground=color, font=(FONT, 11, 'bold'), spacing1=5)
        self.detail.tag_configure('value', foreground=MUTED, font=('Consolas', 10))
        self.detail.tag_configure('note', foreground=MUTED, spacing3=10)
        root.bind('<F5>', lambda event: self.reload())
        self.reload()

    def choose(self):
        filename = filedialog.askopenfilename(title='选择 Codex 配置', filetypes=[('TOML 配置', '*.toml')])
        if filename:
            self.source = Path(filename)
            self.simulated = False
            self.reload()

    def switch(self):
        self.simulated = not self.simulated
        self.reload()

    def reload(self):
        self.error = ''
        self.toggle.configure(text='返回配置' if self.simulated else '查看示例')
        if self.simulated:
            self.services, self.previous = demo()
            self.heading.configure(text='故障示例 · 更新后的路径变化')
            self.location.configure(text='以下为模拟数据。选择左侧服务查看具体原因。')
            baseline = '模拟基准'
        else:
            self.heading.configure(text='Codex 路径检查')
            self.location.configure(text=str(self.source))
            try:
                self.services = scan(self.source)
            except ConfigError as exc:
                self.services = []
                self.error = str(exc)
            baseline, self.previous = read_baseline(self.source)
        self.baseline.configure(text='基准  /  ' + baseline)
        self.save.configure(state='disabled' if self.error or self.simulated else 'normal')
        self.export.configure(state='disabled' if self.error else 'normal')
        self.changes, removed = compare(self.services, self.previous)
        for widget in self.summary.winfo_children():
            widget.destroy()
        counts = {state: sum(s.state == state for s in self.services) for state in STATES}
        stats = [('路径可用', counts['ok'], '#82ebc1'), ('发现异常', counts['error'], '#ffad98'),
                 ('待确认', counts['review'], '#ffcf83'), ('已跳过', counts['skip'], '#c1d0df'),
                 ('变化 / 移除', f'{len(self.changes)} / {removed}' if self.previous is not None else '—', WHITE)]
        for index, (title, number, color) in enumerate(stats):
            self.summary.columnconfigure(index, weight=1, uniform='stats')
            cell = tk.Frame(self.summary, bg=INK)
            cell.grid(row=0, column=index)
            label(cell, title, 10, '#d9e6f0').pack()
            label(cell, '—' if self.error else str(number), 17, color, True).pack()
        self.list_title.configure(text=f'服务列表  /  {len(self.services)}')
        self.table.delete(*self.table.get_children())
        order = sorted(enumerate(self.services), key=lambda pair: list(STATES).index(pair[1].state))
        for i, service in order:
            change = '  Δ' if service.name in self.changes else ''
            name = service.name.replace('\n', ' ').replace('\t', ' ')
            self.table.insert('', 'end', iid=str(i), tags=(service.state,),
                              values=(f'  S{i+1:02}   {name}', STATES[service.state] + change))
        if order:
            self.table.selection_set(str(order[0][0]))
        self.describe()

    def describe(self, event=None):
        view = self.detail
        view.configure(state='normal')
        view.delete('1.0', 'end')
        selection = self.table.selection()
        if not selection:
            self.detail_title.configure(text='配置提示')
            view.insert('end', self.error or '当前文件没有声明 MCP 服务。', 'title')
            view.insert('end', '\n\n可选择其他 TOML 文件，或点击“查看示例”体验检查与对比。', 'note')
        else:
            i = int(selection[0])
            service = self.services[i]
            self.detail_title.configure(text=f'检查详情  /  S{i+1:02}')
            view.insert('end', service.name + '    ', 'title')
            view.insert('end', STATES[service.state] + '\n', service.state)
            if service.name in self.changes:
                view.insert('end', 'Δ  相比基准\n', 'change')
                for line in self.changes[service.name]:
                    view.insert('end', line + '\n')
            for check in service.checks:
                state, text, note = RULES[check.code]
                view.insert('end', f'{check.field}   ·   {text}\n', state)
                if check.value:
                    view.insert('end', check.value + '\n', 'value')
                view.insert('end', note + '\n', 'note')
            view.insert('end', '仅检查当前文件和本地路径，未启动服务或测试网络。', 'note')
        view.configure(state='disabled')

    def set_baseline(self):
        if not messagebox.askokcancel('保存为基准', '将当前检查结果作为下次对比基准，替换此文件的旧基准。\n仅保存状态、指纹和时间。'):
            return
        try:
            save_baseline(self.source, self.services)
        except OSError:
            messagebox.showerror('保存失败', '无法写入本地应用数据目录。')
            return
        self.reload()

    def preview(self):
        content = report(self.services, self.previous)
        if self.simulated:
            content = '【模拟示例】\n\n' + content
        dialog = tk.Toplevel(self.root, bg=BG)
        dialog.title('预览脱敏报告 · MCP PathLens')
        dialog.geometry('690x540')
        dialog.transient(self.root)
        dialog.grab_set()
        label(dialog, '报告省略服务名、实际路径、地址、环境变量与参数值。', 10, MUTED).pack(pady=12)
        footer = tk.Frame(dialog, bg=BG)
        footer.pack(side='bottom', fill='x', padx=16, pady=12)
        button(footer, '保存 Markdown', lambda: self.export_file(dialog, content), True).pack(side='right')
        button(footer, '关闭', dialog.destroy).pack(side='right', padx=10)
        box = text_box(dialog)
        box.insert('end', content)
        box.configure(state='disabled')

    def export_file(self, parent, content):
        filename = filedialog.asksaveasfilename(parent=parent, title='保存脱敏报告',
                    initialfile='mcp-pathlens.md', defaultextension='.md', filetypes=[('Markdown', '*.md')])
        if filename:
            target = Path(filename)
            try:
                if target.suffix.lower() != '.md' or target.resolve() == self.source.resolve():
                    messagebox.showerror('请选择其他文件', '请保存到独立的 .md 文件。', parent=parent)
                    return
                write_text(target, content)
                parent.destroy()
            except OSError:
                messagebox.showerror('导出失败', '无法写入所选位置，请更换目录。', parent=parent)


if __name__ == '__main__':
    if sys.platform == 'win32':
        ctypes.windll.user32.SetProcessDPIAware()
    window = tk.Tk()
    App(window)
    window.mainloop()
