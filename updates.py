"""Opt-in release checks. Installation always starts on the GitHub release page."""

import queue
import re
import threading
import tkinter as tk
import webbrowser
from datetime import date
from http.client import HTTPException
from urllib.request import Request, urlopen

from pathlens import VERSION

REPOSITORY = 'yan299938-max/MCP-PathLens'
RELEASES = f'https://github.com/{REPOSITORY}/releases'


def version_tuple(tag):
    if not isinstance(tag, str) or not re.fullmatch(r'v?[0-9]{1,6}[.][0-9]{1,6}[.][0-9]{1,6}', tag):
        raise ValueError('Invalid version')
    return tuple(map(int, tag.removeprefix('v').split('.')))


def latest_release():
    request = Request(RELEASES + '/latest', method='HEAD',
                      headers={'User-Agent': 'MCP-PathLens/' + VERSION})
    with urlopen(request, timeout=8) as response:
        prefix = RELEASES + '/tag/'
        if not response.url.startswith(prefix):
            raise ValueError('Unexpected release URL')
        tag = response.url.removeprefix(prefix)
    version_tuple(tag)
    return tag


class Updates:
    def __init__(self, app, prefs):
        self.app = app
        self.auto = prefs.get('check_updates') is True
        self.checked = prefs.get('last_check', '')
        self.latest = None
        self.busy = False
        self.failed = False
        self.window = None
        app.root.after(2000, self.daily)

    def daily(self):
        if self.auto and self.checked != date.today().isoformat():
            self.check()
        self.app.root.after(3600000, self.daily)

    def toggle(self):
        self.auto = self.enabled.get()
        self.app.save_preferences()
        if self.auto and self.checked != date.today().isoformat():
            self.check()

    def check(self):
        if self.busy:
            return
        self.busy = True
        self.failed = False
        self.checked = date.today().isoformat()
        self.app.save_preferences()
        self.refresh()
        messages = queue.SimpleQueue()

        def worker():
            try:
                messages.put(latest_release())
            except (ValueError, OSError, HTTPException, RecursionError):
                messages.put(None)

        def receive():
            try:
                tag = messages.get_nowait()
            except queue.Empty:
                self.app.root.after(150, receive)
                return
            self.latest = tag
            self.failed = tag is None
            self.busy = False
            self.refresh()

        threading.Thread(target=worker, daemon=True).start()
        self.app.root.after(150, receive)

    def refresh(self):
        app, t = self.app, self.app.tr
        newer = self.latest and version_tuple(self.latest) > version_tuple(VERSION)
        app.update_link.configure(text=t('发现新版本', 'Update available') if newer else t('版本更新', 'Updates'))
        if not self.window or not self.window.winfo_exists():
            return
        if self.busy:
            text = t('正在连接 GitHub…', 'Checking GitHub…')
        elif self.failed:
            text = t('检查失败，请稍后重试或打开发布页。', 'Check failed. Retry later or open Releases.')
        elif newer:
            text = t('发现新版本 ', 'New version available ') + self.latest
        elif self.latest:
            text = t('当前已是最新版本。', 'You are up to date.')
        else:
            text = t('点击检查以查询 GitHub 正式版。', 'Check GitHub for the latest stable release.')
        self.status.configure(text=text)
        self.button.configure(state='disabled' if self.busy else 'normal')

    def open(self):
        app, t, colors = self.app, self.app.tr, self.app.colors
        self.window = window = tk.Toplevel(app.root, bg=colors['card'], padx=24, pady=20)
        window.title(t('版本更新', 'Updates'))
        window.transient(app.root)
        window.grab_set()
        window.bind('<Escape>', lambda event: window.destroy())
        app.label(window, 'MCP PathLens  v' + VERSION, 16, bold=True).pack(anchor='w')
        self.status = app.label(window, '', 10, 'muted')
        self.status.pack(anchor='w', pady=12)
        self.enabled = tk.BooleanVar(window, self.auto)
        tk.Checkbutton(window, text=t('每天自动检查 GitHub 更新', 'Check GitHub automatically each day'),
                       variable=self.enabled, command=self.toggle, bg=colors['card'], fg=colors['ink'],
                       activebackground=colors['card'], activeforeground=colors['ink'],
                       selectcolor=colors['soft']).pack(anchor='w')
        self.button = app.button(window, t('立即检查', 'Check now'), self.check, True)
        self.button.pack(side='left', pady=(16, 0))
        app.button(window, t('打开发布页', 'Open releases'), lambda: webbrowser.open(RELEASES)).pack(
            side='left', padx=10, pady=(16, 0))
        self.refresh()
