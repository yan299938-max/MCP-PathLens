"""Overview and baseline views for the current scan."""

from collections import Counter
import tkinter as tk
from tkinter import ttk

from pathlens import rule, snapshot


ACCENTS = {'ok': '#10aa8b', 'error': '#ed6659', 'review': '#e5a039', 'skip': '#92a7be'}


def attach_scrollbar(widget):
    bar = ttk.Scrollbar(widget.master, command=widget.yview)

    def update(start, end):
        bar.set(start, end)
        if float(start) <= 0 and float(end) >= 1:
            bar.pack_forget()
        elif not bar.winfo_manager():
            bar.pack(side='right', fill='y', before=widget)

    widget.configure(yscrollcommand=update)


def differences(current, saved):
    shared = current.keys() & saved.keys()
    changed = sum(current[key] != saved[key] for key in shared)
    return len(current.keys() - saved.keys()), changed, len(saved.keys() - current.keys())


def clear(page):
    for widget in page.winfo_children():
        widget.destroy()


def panel(app, parent):
    return tk.Frame(parent, bg=app.colors['card'], highlightbackground=app.colors['line'], highlightthickness=1)


def header(app, parent, title, action, callback):
    row = tk.Frame(parent, bg=parent['bg'])
    row.pack(fill='x', padx=18, pady=(13, 7))
    app.label(row, title, 12, bold=True).pack(side='left')
    tk.Button(row, text=action + '  ›', command=callback, font=('Microsoft YaHei UI', 10, 'bold'),
              fg=app.colors['ok'], bg=row['bg'], activebackground=app.colors['active'],
              activeforeground=app.colors['ink'], bd=0, cursor='hand2').pack(side='right')


def ring(app, canvas, counts):
    canvas.delete('all')
    width, height = canvas.winfo_width(), canvas.winfo_height()
    radius = min(width, height) * .43
    if radius < 10:
        return
    x, y = width / 2, height / 2
    bounds = x-radius, y-radius, x+radius, y+radius
    total = sum(counts.values())
    angle = 90
    canvas.create_oval(*bounds, fill=app.colors['soft'], outline='')
    for state, color in ACCENTS.items():
        if not counts[state]:
            continue
        extent = 360 * counts[state] / total
        arc = canvas.create_arc(*bounds, start=angle, extent=-max(.1, extent-1.8), fill=color, outline='')
        canvas.tag_bind(arc, '<Button-1>', lambda _, key=state: app.drill(key))
        angle -= extent
    hole = radius * .78
    canvas.create_oval(x-hole, y-hole, x+hole, y+hole, fill=canvas['bg'], outline='')
    canvas.create_text(x, y-radius*.12, text=str(total), fill=app.colors['ink'],
                       font=('Segoe UI', -int(radius*.45), 'bold'))
    canvas.create_text(x, y+radius*.29, text=app.tr('服务总数', 'Services'), fill=app.colors['muted'],
                       font=('Microsoft YaHei UI', -max(9, int(radius*.16))))


def render_dashboard(app):
    page = app.pages['overview']
    clear(page)
    t, c = app.tr, app.colors
    if app.error or (not app.services and not app.removed):
        message = panel(app, page)
        message.pack(fill='both', expand=True)
        app.label(message, app.error or t('当前配置没有 MCP 服务', 'No MCP services configured'),
                  13, 'error' if app.error else 'ink', True).pack(pady=(60, 18))
        app.button(message, t('选择配置文件', 'Open configuration'), app.choose, True).pack()
        app.button(message, t('查看示例', 'Try demo'), app.switch).pack(pady=10)
        return
    counts = Counter(s.state for s in app.services)
    page.columnconfigure(0, weight=55, uniform='top')
    page.columnconfigure(1, weight=45, uniform='top')
    page.rowconfigure(0, weight=43, uniform='rows')
    page.rowconfigure(1, weight=57, uniform='rows')
    health = panel(app, page)
    health.grid(row=0, column=0, sticky='nsew', padx=(0, 8), pady=(0, 8))
    header(app, health, t('服务状态', 'Service status'), t('全部服务', 'All services'), lambda: app.drill('all'))
    legend = tk.Frame(health, bg=c['card'])
    legend.pack(side='right', fill='y', padx=(0, 20), pady=(0, 14))
    for i, state in enumerate(ACCENTS):
        legend.rowconfigure(i, weight=1)
        name = tk.Button(legend, text='●   ' + app.states[state], font=('Microsoft YaHei UI', 10),
                         bg=c['card'], fg=c[state], bd=0, activebackground=c['active'],
                         activeforeground=c['ink'], command=lambda key=state: app.drill(key),
                         anchor='w', width=12, cursor='hand2')
        name.grid(row=i, column=0, sticky='ew')
        app.label(legend, counts[state], 12, bold=True).grid(row=i, column=1, padx=(14, 6))
    canvas = tk.Canvas(health, bg=c['card'], height=1, width=1, highlightthickness=0, cursor='hand2')
    canvas.pack(fill='both', expand=True, padx=12, pady=(0, 12))
    canvas.bind('<Configure>', lambda _: ring(app, canvas, counts))
    changes = panel(app, page)
    changes.grid(row=0, column=1, sticky='nsew', padx=(8, 0), pady=(0, 8))
    header(app, changes, t('与基准对比', 'Since baseline'), t('历史', 'History'), lambda: app.navigate('history'))
    if app.previous is None:
        note = t('历史文件不可读', 'History unavailable') if app.history_error else t(
            '保存当前检查结果，更新后即可对比。', 'Save a baseline to compare after an update.')
        app.label(changes, note, 10, 'muted').pack(pady=14)
        if not app.history_error:
            app.button(changes, t('保存首个基准', 'Save first baseline'), app.set_baseline, True).pack()
    else:
        app.label(changes, app.baseline.get(), 10, 'muted').pack(anchor='w', padx=20)
        action = app.button(changes, t('查看变化详情', 'Inspect changes'), lambda: app.drill('change'))
        action.pack(side='bottom', fill='x', padx=18, pady=(2, 14))
        metrics = tk.Frame(changes, bg=c['card'])
        metrics.pack(fill='both', expand=True)
        names = [t('新增', 'Added'), t('变化', 'Changed'), t('移除', 'Removed')]
        for name, count in zip(names, differences(snapshot(app.services), app.previous)):
            cell = tk.Frame(metrics, bg=c['card'])
            cell.pack(side='left', expand=True)
            app.label(cell, count, 18, bold=True).pack()
            app.label(cell, name, 9, 'muted').pack()
    issues = panel(app, page)
    issues.grid(row=1, column=0, columnspan=2, sticky='nsew', pady=(8, 0))
    header(app, issues, t('服务检查结果', 'Service checks'), t('打开诊断', 'View details'), lambda: app.drill('all'))
    columns = [('service', t('服务', 'Service'), 220), ('state', t('状态', 'Status'), 110),
               ('field', t('字段', 'Field'), 130), ('reason', t('检查结果', 'Finding'), 280)]
    table = make_table(app, issues, columns)
    priority = list(app.states)
    for i, service in sorted(enumerate(app.services), key=lambda item: priority.index(item[1].state)):
        check = next(c for c in service.checks if c.severity == service.state)
        table.insert('', 'end', iid=str(i), tags=(service.state,), values=(
            '  ' + ' '.join(service.name.split()), '●  ' + app.states[service.state],
            check.field, rule(check.code, app.english)[0] + ('    Δ' if service.name in app.changes else '')))
    bind_open(table, lambda i: app.drill('all', app.services[i].name))


def make_table(app, parent, columns):
    c = app.colors
    app.style.configure('Overview.Treeview.Heading', font=('Microsoft YaHei UI', 9, 'bold'),
                        background=c['soft'], foreground=c['muted'], relief='flat', padding=8)
    app.style.map('Overview.Treeview.Heading', background=[('active', c['soft'])])
    body = tk.Frame(parent, bg=c['card'])
    body.pack(fill='both', expand=True, padx=16, pady=(6, 12))
    table = ttk.Treeview(body, columns=[col[0] for col in columns], show='headings', selectmode='browse',
                         style='Overview.Treeview', cursor='hand2', height=1)
    for key, title, width in columns:
        table.heading(key, text=title, anchor='w')
        table.column(key, width=width, minwidth=70)
    for state in ACCENTS:
        table.tag_configure(state, foreground=c[state] if state in ('review', 'error') else c['ink'])
    table.pack(fill='both', expand=True)
    attach_scrollbar(table)
    return table


def bind_open(table, callback):
    def click(event):
        row = table.identify_row(event.y)
        if row:
            callback(int(row))
            return 'break'
    table.bind('<Button-1>', click)
    table.bind('<Return>', lambda _: callback(int(table.focus())) if table.focus() else None)


def render_history(app):
    page = app.pages['history']
    clear(page)
    t = app.tr
    body = panel(app, page)
    body.pack(fill='both', expand=True)
    if app.history_error or app.error or not app.history:
        note = t('历史文件不可读', 'History unavailable') if app.history_error else t(
            '保存第一个基准后，历史记录会显示在这里。', 'Save your first baseline to start a history.')
        app.label(body, app.error or note, 12, 'muted').pack(pady=48)
        return
    app.label(body, t('选择一行，查看当前配置相对该基准的变化。',
                      'Select a baseline to inspect changes in the current configuration.'),
              10, 'muted').pack(anchor='w', padx=20, pady=16)
    columns = [('time', t('对比基准', 'Baseline'), 275), ('count', t('服务总数', 'Services'), 110),
               ('new', t('新增', 'Added'), 100), ('changed', t('变化', 'Changed'), 105),
               ('removed', t('移除', 'Removed'), 105)]
    table = make_table(app, body, columns)
    current = snapshot(app.services)
    for i, entry in enumerate(app.history):
        saved = entry['items']
        table.insert('', 'end', iid=str(i), values=('  ' + app.baseline['values'][i], len(saved),
                                                   *differences(current, saved)))
    table.selection_set(str(app.baseline.current()))
    table.see(str(app.baseline.current()))
    bind_open(table, app.open_snapshot)
