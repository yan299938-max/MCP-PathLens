"""All-client usage summary and monthly budget."""

import re
import tkinter as tk
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from tkinter import simpledialog, messagebox
from tkinter.font import Font

from PIL import Image, ImageDraw, ImageTk

from dashboard import clear, panel, header
from cost_dialog import CostDialog
from pricing import summarize_costs
from trends import project_month
from usage import Usage, demo_usage


def parse_budget(value):
    if not value:
        return None
    if not re.fullmatch(r'[0-9]{1,8}(?:[.][0-9]{1,2})?', value) or Decimal(value) <= 0:
        raise ValueError
    return Decimal(value)


def week_series(data, today, rates):
    days = {today - timedelta(days=offset): defaultdict(Usage) for offset in range(6, -1, -1)}
    for (day, name, project, session), row in data.buckets.items():
        if day in days:
            days[day][name].add(row)
    points = []
    for day, models in days.items():
        costs = summarize_costs(models, data.client, rates)
        amount = costs.subtotal if costs.total_tokens == costs.priced_tokens else None
        points.append((day, costs.total_tokens, amount))
    return points


class Home:
    def __init__(self, app, prefs):
        self.app = app
        self.auto = prefs.get('auto_refresh') is True
        self.timer = None
        self.today = date.today()
        try:
            self.budget = parse_budget(prefs.get('budget'))
        except (TypeError, ValueError):
            self.budget = None
        self.schedule()

    def watch_date(self):
        today = date.today()
        if self.today != today and not self.app.root.grab_current():
            self.today = today
            self.app.usage.render_visible()
            self.app.tray.update()
        self.app.root.after(30_000, self.watch_date)

    def schedule(self):
        if self.timer is not None:
            self.app.root.after_cancel(self.timer)
        self.timer = self.app.root.after(300_000, self.tick) if self.auto else None

    def tick(self):
        self.timer = None
        self.schedule()
        if self.auto and not self.app.root.grab_current():
            self.app.usage.refresh()

    def toggle_auto(self):
        self.auto = not self.auto
        self.schedule()
        self.app.save_preferences()
        self.render()

    def edit_budget(self):
        t = self.app.tr
        value = simpledialog.askstring(t('月度预算', 'Monthly budget'),
            t('每月预算（美元），留空可移除。', 'Monthly limit in USD. Leave blank to remove.'),
            initialvalue=str(self.budget or ''), parent=self.app.root)
        if value is None:
            return
        try:
            self.budget = parse_budget(value.strip())
        except ValueError:
            messagebox.showerror('MCP PathLens', t('请输入正数，最多 8 位整数和 2 位小数。',
                                 'Use a positive amount with up to 8 whole and 2 decimal digits.'))
            return
        self.app.save_preferences()
        self.render()

    def switch_demo(self):
        self.app.usage.switch()

    def details(self):
        usage = self.app.usage
        usage.days = 7
        usage.project = usage.model = usage.focus_day = None
        usage.group = 'model'
        if not usage.demo:
            usage.client = 'All'
            usage.data = usage.sources.get('All')
        self.app.navigate('usage')

    def render(self):
        app = self.app
        if app.page != 'home':
            return
        page = app.pages['home']
        clear(page)
        t, colors, usage = app.tr, app.colors, app.usage
        data = demo_usage() if usage.demo else usage.sources.get('All')
        top = tk.Frame(page, bg=colors['bg'])
        top.pack(fill='x')
        app.label(top, t('用量首页', 'Dashboard'), 18, bold=True).pack(side='left')
        refresh = app.button(top, t('刷新', 'Refresh'), usage.refresh, True)
        refresh.pack(side='right')
        if usage.busy or usage.demo:
            refresh.configure(state='disabled', bg=colors['soft'], disabledforeground=colors['muted'])
        label = t('返回本机', 'Local data') if usage.demo else t('离线示例', 'Offline demo')
        if usage.demo or (data and data.buckets):
            app.button(top, label, self.switch_demo).pack(side='right', padx=9)
        if not usage.demo:
            label = t('自动刷新 · 5 分钟', 'Auto · 5 min') if self.auto else t('自动刷新 · 关', 'Auto · Off')
            app.button(top, label, self.toggle_auto, self.auto).pack(side='right', padx=(0, 0 if data and data.buckets else 9))
        if usage.demo:
            status = t('离线示例  ·  模拟用量与价格', 'Offline demo  ·  Simulated usage and rates')
        elif usage.busy:
            status = t('正在汇总本机日志…', 'Reading local logs…')
        elif usage.failed:
            status = t('日志扫描失败，请检查目录权限并重试。', 'Scan failed. Check log permissions and retry.')
            if usage.updated:
                status += t('  ·  上次更新 ', '  ·  Last update ') + usage.updated
        elif usage.rates is None:
            status = t('价格库读取失败，已暂停估算。请检查后按 F5 重试。', 'Rates unavailable. Estimates paused. Press F5 to retry.')
        else:
            status = t('全部客户端  ·  本机时间  ·  更新于 ', 'All clients  ·  Local time  ·  Updated ') + usage.updated
            if data and data.skipped:
                status += t(f'  ·  跳过 {data.skipped} 项', f'  ·  {data.skipped} skipped')
        problem = not usage.demo and not usage.busy and (usage.failed or usage.rates is None)
        app.label(page, status, 9, 'error' if problem else 'muted').pack(anchor='w', pady=(3, 14))
        if not data or not data.buckets:
            empty = panel(app, page)
            empty.pack(fill='both', expand=True)
            hint = t('正在读取…', 'Loading…') if usage.busy else t('暂无本机用量记录', 'No usage records found')
            if usage.failed:
                hint = t('未能读取本机日志', 'Could not load local logs')
            app.label(empty, hint, 14, bold=True).pack(pady=(80, 15))
            app.label(empty, 'Codex   ·   Claude Code   ·   Gemini CLI   ·   OpenCode   ·   Cline   ·   Roo Code', 10, 'ok', True).pack()
            app.label(empty, t('在任一客户端完成一次对话后按 F5，或先用模拟数据试试。',
                               'Finish a chat in a supported client and press F5, or try the demo.'),
                      10, 'muted').pack(pady=(6, 18))
            app.button(empty, t('体验离线示例', 'Explore demo'), self.switch_demo, True).pack()
            return
        today = date.today()
        _, _, month = data.summarize(today.day, today)
        costs = summarize_costs(month, data.client, usage.rates)
        if costs.priced_tokens < costs.total_tokens and usage.rates is not None and not usage.busy and not usage.demo:
            app.button(top, t('补充单价', 'Review prices'),
                       lambda: CostDialog(usage, month=month, today=today)).pack(side='right', padx=9)
        _, forecast = project_month(today, costs)
        week = week_series(data, today, usage.rates)
        _, tokens, amount = week[-1]
        previous = week[-2][1]
        change = f'{(tokens - previous) / previous:+.1%}' if previous else '—'
        daily_note = t('较昨日 ', 'vs yesterday ') + change
        price_note = t('模拟价格', 'Demo rates') if usage.demo else t('参考价或自定义价', 'Reference or custom')
        if not tokens:
            price_note = t('今日暂无记录', 'No records today')
        elif amount is None:
            price_note = t('今日计价不全', 'Partial pricing')
        coverage = t('计价覆盖 ', 'Priced ') + costs.coverage
        forecast_note = t('按本月日均推算', 'Daily average × days') if forecast is not None else t('需完整计价', 'Full pricing needed')
        if not costs.total_tokens:
            forecast_note = t('本月暂无记录', 'No records this month')
        notes = [daily_note, price_note, coverage, forecast_note]
        stats = tk.Frame(page, bg=colors['bg'])
        stats.pack(fill='x', pady=(0, 14))
        metrics = [(t('今日 Token', 'Tokens today'), f'{tokens:,}', 'ink'),
                   (t('今日估算', 'Today’s estimate'), app.money(amount), 'ok'),
                   (t('本月已计价小计', 'Monthly subtotal'), app.money(costs.subtotal), 'change'),
                   (t('预计整月费用', 'Projected cost'), app.money(forecast), 'ink')]
        for index, (label, value, color) in enumerate(metrics):
            stats.columnconfigure(index, weight=1, uniform='metrics')
            box = panel(app, stats)
            box.grid(row=0, column=index, sticky='nsew', padx=(0, 10 if index < 3 else 0))
            app.label(box, label, 10, 'muted').pack(anchor='w', padx=14, pady=(10, 3))
            app.label(box, value, 16 if len(value) < 12 else 12, color, True).pack(anchor='w', padx=14)
            app.label(box, notes[index], 9, 'muted').pack(anchor='w', padx=14, pady=(3, 10))
        self.show_budget(page, costs)
        charts = tk.Frame(page, bg=colors['bg'])
        charts.pack(fill='both', expand=True, pady=(0, 14))
        charts.columnconfigure(0, weight=3, uniform='plot')
        charts.columnconfigure(1, weight=2, uniform='plot')
        charts.rowconfigure(0, weight=1)
        left = panel(app, charts)
        left.grid(row=0, column=0, sticky='nsew', padx=(0, 12))
        right = panel(app, charts)
        right.grid(row=0, column=1, sticky='nsew')
        header(app, left, t('近 7 天', 'Last 7 days'), t('用量明细', 'Details'), self.details)
        self.lines(left, week)
        app.label(right, t('本月模型占比', 'Monthly token share'), 12, bold=True).pack(anchor='w', padx=14, pady=(14, 0))
        self.ring(right, month, costs.total_tokens)

    def show_budget(self, page, costs):
        app = self.app
        t = app.tr
        box = panel(app, page)
        box.pack(side='bottom', fill='x')
        row = tk.Frame(box, bg=app.colors['card'])
        row.pack(fill='x', padx=15, pady=(10, 8))
        budget = Decimal('200') if app.usage.demo else self.budget
        title = t('月度预算', 'Monthly budget')
        if budget:
            title += '   ' + app.money(budget)
        app.label(row, title, 11, bold=True).pack(side='left')
        if not app.usage.demo:
            app.button(row, t('设置预算', 'Set budget'), self.edit_budget).pack(side='right')
        text = t('设置每月美元上限以查看进度', 'Set a USD limit to track spending') if not budget else t('暂无已计价用量', 'No priced usage')
        color = 'ok'
        if budget and costs.subtotal is not None:
            ratio = costs.subtotal / budget
            if ratio > 1:
                color = 'error'
            text = t(f'已计价用量占预算 {ratio:.1%}', f'Priced usage · {ratio:.1%} of budget')
            if costs.total_tokens == costs.priced_tokens:
                balance = budget - costs.subtotal
                label = t('超出', 'Over by') if balance < 0 else t('剩余', 'Remaining')
                text = t(f'已用 {ratio:.1%}', f'Used {ratio:.1%}') + f'   ·   {label} {app.money(abs(balance))}'
            bar = tk.Frame(box, bg=app.colors['soft'], height=6)
            bar.pack(fill='x', padx=15, pady=(0, 12))
            tk.Frame(bar, bg=app.colors[color]).place(relwidth=min(1, float(ratio)), relheight=1)
        app.label(row, text, 10, color, True).pack(side='left', padx=14)
        if app.subscription and not app.usage.demo:
            comparison = t('本月 API 等值小计', 'Month-to-date API subtotal') + ' ' + app.money(costs.subtotal)
            comparison += t('   /   月订阅费 ', '   /   Monthly plan ') + app.money(app.subscription)
            if costs.subtotal is not None:
                comparison += f'   ·   {costs.subtotal / app.subscription:.2f}×'
            if costs.priced_tokens < costs.total_tokens:
                comparison += t('（仅已计价部分）', ' (partial)')
            app.label(box, comparison, 9, 'muted').pack(anchor='w', padx=15, pady=(0, 10))

    def lines(self, parent, week):
        app, colors = self.app, self.app.colors
        legend = tk.Frame(parent, bg=colors['card'])
        legend.pack(fill='x', padx=18)
        currency = 'CNY' if app.exchange else 'USD'
        for column, label, color in [(1, 'Token', 'change'), (2, currency, 'ok')]:
            peak = max((point[column] for point in week if point[column] is not None), default=None)
            value = f'{peak:,}' if column == 1 else app.money(peak)
            title = app.tr('峰值', 'peak')
            symbol = '●' if column == 1 else '◆'
            app.label(legend, f'{symbol} {label} {title}  {value}', 9, color, True).pack(side='left', padx=(0, 15))
        hint = app.tr('双轴独立刻度 · 悬停查看每日数值', 'Separate scales · Hover for daily totals')
        if any(tokens and amount is None for _, tokens, amount in week):
            hint = app.tr('计价不全的日期省略费用点', 'Cost omitted on partially priced days')
        readout = app.label(parent, hint, 9, 'muted')
        readout.pack(side='bottom', anchor='w', padx=18, pady=(0, 12))
        canvas = tk.Canvas(parent, width=1, height=1, bg=colors['card'], highlightthickness=0)
        canvas.pack(fill='both', expand=True, padx=12, pady=6)

        def draw(event):
            canvas.delete('all')
            width, height = event.width, event.height
            if width < 160 or height < 70:
                return
            bottom = height - 28
            for index in range(5):
                y = 12 + index * (bottom - 12) / 4
                canvas.create_line(24, y, width - 24, y, fill=colors['line'], dash=(3, 4))
            for index, (day, _, _) in enumerate(week):
                x = 24 + index * (width - 48) / 6
                canvas.create_text(x, height - 11, text=day.strftime('%m/%d'), fill=colors['muted'])
            layer = Image.new('RGBA', (width * 2, height * 2))
            pen = ImageDraw.Draw(layer)
            for column, color in [(1, colors['change']), (2, colors['ok'])]:
                values = [point[column] for point in week]
                peak = max((value for value in values if value is not None), default=0)
                previous = None
                for index, value in enumerate(values):
                    if value is None:
                        previous = None
                        continue
                    x = 24 + index * (width - 48) / 6
                    y = bottom - float(value / (peak or 1)) * (bottom - 12)
                    px, py = round(x * 2), round(y * 2)
                    if previous:
                        if column == 1:
                            pen.polygon([previous, (px, py), (px, bottom*2), (previous[0], bottom*2)],
                                        fill=color + '14')
                        pen.line([previous, (px, py)], fill=color, width=5 if column == 1 else 3)
                    if column == 1:
                        pen.ellipse((px-9, py-9, px+9, py+9), fill=color, outline=colors['card'], width=2)
                    else:
                        pen.polygon([(px, py-8), (px+8, py), (px, py+8), (px-8, py)], fill=color, outline=colors['card'])
                    previous = px, py
            canvas.series = ImageTk.PhotoImage(layer.resize((width, height), Image.Resampling.LANCZOS))
            canvas.create_image(0, 0, anchor='nw', image=canvas.series)

        def hover(event):
            index = round((event.x - 24) * 6 / max(1, canvas.winfo_width() - 48))
            index = max(0, min(index, 6))
            day, tokens, amount = week[index]
            x = 24 + index * (canvas.winfo_width() - 48) / 6
            canvas.delete('guide')
            canvas.create_line(x, 10, x, canvas.winfo_height() - 26, fill=colors['muted'], dash=(3, 3), tags='guide')
            canvas.tag_lower('guide')
            readout.configure(text=f'{day}    ·    {tokens:,} Token    ·    {app.money(amount)}')

        def leave(event):
            canvas.delete('guide')
            readout.configure(text=hint)

        canvas.bind('<Configure>', draw)
        canvas.bind('<Motion>', hover)
        canvas.bind('<Leave>', leave)

    def ring(self, parent, models, total):
        app, colors = self.app, self.app.colors
        if not total:
            app.label(parent, app.tr('本月暂无记录', 'No usage this month'), 10, 'muted').pack(expand=True)
            return
        palette = [colors['ok'], colors['change'], '#ca8632', '#9677ce', colors['skip']]
        segments = [(name or app.tr('未知模型', 'Unknown'), row.total) for name, row in models.items()]
        if len(segments) > 5:
            segments = segments[:4] + [(app.tr('其他', 'Other'), sum(count for _, count in segments[4:]))]
        legend = tk.Frame(parent, bg=colors['card'])
        legend.pack(side='bottom', fill='x', padx=15, pady=(0, 10))
        for index, (name, count) in enumerate(segments):
            row = tk.Frame(legend, bg=colors['card'])
            row.pack(fill='x', pady=2)
            dot = app.label(row, '● ', 9)
            dot.configure(fg=palette[index])
            dot.pack(side='left')
            app.label(row, f'{count / total:.1%}', 9, bold=True).pack(side='right')
            label = app.label(row, name, 9)
            label.pack(side='left', fill='x', expand=True)
            label.bind('<Configure>', lambda event, text=name: fit_name(event.widget, text, event.width))

        def fit_name(label, name, width):
            font = Font(font=label['font'])
            short = name
            if font.measure(name) > width:
                for length in range(min(len(name)//2, 32), 0, -1):
                    short = name[:length] + '…' + name[-length:]
                    if font.measure(short) <= width:
                        break
            if label['text'] != short:
                label.configure(text=short)
        canvas = tk.Canvas(parent, width=1, height=1, bg=colors['card'], highlightthickness=0)
        canvas.pack(fill='both', expand=True)

        def draw(event):
            canvas.delete('all')
            x, y = event.width / 2, event.height / 2
            radius = int(min(x, y, 147 * app.scale) * .88)
            if radius < 12:
                return
            size = radius * 6
            chart = Image.new('RGB', (size, size), colors['card'])
            brush = ImageDraw.Draw(chart)
            bounds = (1, 1, size-2, size-2)
            angle = -90
            for index, (_, count) in enumerate(segments):
                extent = 360 * count / total
                brush.pieslice(bounds, angle, angle + extent, fill=palette[index], outline=colors['card'], width=3)
                angle += extent
            inset = round(size * .112)
            brush.ellipse((inset, inset, size-inset, size-inset), fill=colors['card'])
            canvas.image = ImageTk.PhotoImage(chart.resize((2*radius, 2*radius), Image.Resampling.LANCZOS))
            canvas.create_image(x, y, image=canvas.image)
            if radius > 48 * app.scale:
                lead, count = segments[0]
                canvas.create_text(x, y-9, text=f'{count/total:.1%}', fill=colors['ink'], font=('Segoe UI', 16, 'bold'))
                font = Font(family='Segoe UI', size=9)
                caption = lead if font.measure(lead) < radius*1.35 else app.tr('首位模型', 'Top model')
                canvas.create_text(x, y+16, text=caption, fill=colors['muted'], font=('Segoe UI', 9))

        canvas.bind('<Configure>', draw)
