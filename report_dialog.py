"""Preview and export one snapshot of the usage dashboard."""

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from usage_report import periods, render_report, save_png, summarize_report


class ReportDialog:
    def __init__(self, usage, data):
        self.usage = usage
        self.data = data
        self.app = app = usage.app
        c, t = app.colors, app.tr
        self.image = None
        self.preview = None
        self.pending = None
        self.options = periods(data, usage.day, usage.days, usage.focus_day, app.english)
        self.dialog = w = tk.Toplevel(app.root, bg=c['bg'])
        w.title(t('使用报告', 'Usage report') + ' · MCP PathLens')
        w.transient(app.root)
        w.grab_set()
        w.bind('<Escape>', lambda _: w.destroy())
        width = min(w.winfo_screenwidth()-50, round(960*app.scale))
        height = min(w.winfo_screenheight()-95, round(825*app.scale))
        w.geometry(f'{width}x{height}')
        w.minsize(min(735, width), min(550, height))
        self.dark = tk.BooleanVar(w, True)
        self.hidden = tk.BooleanVar(w, False)
        side = tk.Frame(w, bg=c['card'], width=round(310*app.scale), padx=20, pady=22)
        side.pack(side='right', fill='y')
        side.pack_propagate(False)
        app.label(side, t('使用报告', 'Usage report'), 16, bold=True).pack(anchor='w')
        app.label(side, 'PNG    /    1080 × 1440', 10, 'muted').pack(anchor='w', pady=(4, 20))
        self.save = app.button(side, t('保存 PNG 海报', 'Save PNG'), self.export, True)
        self.save.pack(side='bottom', fill='x')
        app.button(side, t('关闭预览', 'Close preview'), w.destroy).pack(side='bottom', fill='x', pady=10)
        app.label(side, t('统计范围', 'Period'), 10, bold=True).pack(anchor='w')
        self.picker = ttk.Combobox(side, state='readonly', values=[p.title for p in self.options],
                                   font=('Microsoft YaHei UI', 10))
        self.picker.pack(fill='x', pady=(6, 10))
        self.picker.current(0)
        self.picker.bind('<<ComboboxSelected>>', self.update)
        self.scope = app.label(side, '', 9, 'muted')
        self.scope.configure(justify='left', wraplength=round(250*app.scale))
        self.scope.pack(fill='x', pady=(0, 10))
        for title, var in [(t('深色海报', 'Dark poster'), self.dark), (t('隐藏模型名称', 'Hide model names'), self.hidden)]:
            tk.Checkbutton(side, text=title, variable=var, command=self.update,
                           bg=c['card'], fg=c['ink'], selectcolor=c['soft'], activeforeground=c['ink'],
                           activebackground=c['card'], font=('Microsoft YaHei UI', 10)).pack(anchor='w', pady=4)
        note = app.label(side, t('海报仅含汇总数据和模型排名，省略项目路径、会话标识和对话内容。',
                                 'Only totals and model rankings are included. Paths, session IDs and conversations stay private.'), 9, 'muted')
        note.configure(justify='left', wraplength=round(250*app.scale))
        note.pack(anchor='w', pady=14)
        self.canvas = tk.Label(w, bg=c['bg'], fg=c['ink'], font=('Microsoft YaHei UI', 11), bd=0)
        self.canvas.pack(fill='both', expand=True, padx=16, pady=16)
        self.canvas.bind('<Configure>', self.resize)
        self.update()

    def update(self, event=None):
        u, t = self.usage, self.app.tr
        period = self.options[self.picker.current()]
        scope = (t('使用当前日期、项目和模型筛选。', 'Uses current date, project and model filters.') if period.filtered
                 else t('汇总该时段的全部项目和模型。', 'All projects and models in this period.'))
        self.scope.configure(text=scope)
        self.image = None
        self.save.configure(state='disabled', text=t('保存 PNG 海报', 'Save PNG'))
        report = summarize_report(self.data, period, u.model, u.project)
        if report is None:
            self.canvas.configure(image='', text=t('所选范围内没有用量记录。', 'No recorded usage for this period.'))
            return
        try:
            self.image = render_report(report, self.app.english, self.dark.get(), self.hidden.get(), u.demo)
        except (OSError, ValueError):
            self.canvas.configure(image='', text=t('无法生成海报，请检查系统字体。', 'Check the installed system fonts.'))
            return
        self.save.configure(state='normal')
        self.fit()

    def resize(self, event):
        if self.pending is not None:
            self.canvas.after_cancel(self.pending)
        self.pending = self.canvas.after(50, self.redraw)

    def redraw(self):
        self.pending = None
        self.fit()

    def fit(self):
        if self.image is None:
            return
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if min(width, height) < 10:
            return
        scaled = self.image.copy()
        scaled.thumbnail((width, height), Image.Resampling.LANCZOS)
        self.preview = ImageTk.PhotoImage(scaled, master=self.dialog)
        self.canvas.configure(image=self.preview, text='')

    def export(self):
        period = self.options[self.picker.current()]
        prefix = 'pathlens-demo' if self.usage.demo else 'pathlens'
        name = f'{prefix}-{period.start}-{period.end}.png'
        filename = filedialog.asksaveasfilename(parent=self.dialog, initialfile=name,
                                                defaultextension='.png', filetypes=[('PNG', '*.png')])
        if filename:
            try:
                save_png(self.image, Path(filename))
            except (OSError, ValueError):
                messagebox.showerror('MCP PathLens', self.app.tr('请选择可写入的 PNG 文件。',
                                                                  'Choose a writable PNG file.'), parent=self.dialog)
                return
            self.save.configure(text=self.app.tr('已保存 · 再次导出', 'Saved · Export again'))
