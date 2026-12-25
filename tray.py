"""Windows notification icon. Tk processes menu requests on its own thread."""

import queue
import threading
from datetime import date
from tkinter import messagebox

from PIL import Image
from usage import demo_usage


class Tray:
    def __init__(self, app, path):
        self.app = app
        self.path = path
        self.icon = None

    def title(self):
        usage = self.app.usage
        data = demo_usage() if usage.demo else usage.sources.get('All')
        label = 'PathLens Demo' if usage.demo else 'PathLens'
        if usage.failed and not usage.demo:
            return label + self.app.tr(' · 刷新失败', ' · Refresh failed')
        if data is None:
            return label
        totals, _, _ = data.summarize(1, date.today())
        return label + self.app.tr(' · 今日 ', ' · Today ') + f'{totals.total:,} Token'

    def update(self):
        if self.icon and self.icon.visible:
            self.icon.title = self.title()

    def hide(self):
        if self.icon:
            return
        t = self.app.tr
        self.events = events = queue.SimpleQueue()
        try:
            from pystray import Icon, Menu, MenuItem
            with Image.open(self.path) as image:
                graphic = image.copy()
            menu = Menu(MenuItem(t('打开', 'Open'), lambda: events.put('open'), default=True),
                        MenuItem(t('退出', 'Quit'), lambda: events.put('quit')))
            self.icon = Icon('PathLens', graphic, self.title(), menu)
        except (ImportError, OSError, RuntimeError):
            self.unavailable()
            return
        threading.Thread(target=self.run, args=(self.icon, events), daemon=True).start()
        self.app.root.after(100, self.poll)

    @staticmethod
    def run(icon, events):
        def ready(current):
            try:
                current.visible = True
                events.put('ready')
            except Exception:
                current.stop()
        try:
            icon.run(ready)
        finally:
            events.put('stopped')

    def poll(self):
        try:
            event = self.events.get_nowait()
        except queue.Empty:
            event = None
        if event == 'ready':
            self.update()
            self.app.root.withdraw()
        elif event in ('open', 'quit', 'stopped'):
            self.app.root.deiconify()
            self.app.root.lift()
            self.stop()
            if event == 'quit':
                self.app.close()
            elif event == 'stopped':
                self.unavailable()
            return
        self.app.root.after(100, self.poll)

    def unavailable(self):
        messagebox.showwarning('MCP PathLens', self.app.tr('系统托盘不可用。', 'System tray unavailable.'))

    def stop(self):
        if self.icon:
            self.icon.stop()
            self.icon = None
