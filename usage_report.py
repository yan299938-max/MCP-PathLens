"""A local, shareable summary of the selected Codex usage counters."""

import math
import os
import tempfile
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from usage import Usage


@dataclass(frozen=True)
class Period:
    title: str
    start: date
    end: date
    filtered: bool = False


def periods(data, today, selected_days, focus_day, english):
    current = today.year
    years = {key[0].year for key in data.buckets if key[0] <= today}
    choices = []
    for year in sorted(years, reverse=True):
        end = today if year == current else date(year, 12, 31)
        title = f'{year} 年度回顾' if not english else f'{year} in review'
        if end < date(year, 12, 31):
            title = f'{year} 年至今' if not english else f'{year} year to date'
        choices.append(Period(title, date(year, 1, 1), end))
    choices.append(Period('Last 365 days' if english else '最近 365 天', today - timedelta(days=364), today))
    start = focus_day or today - timedelta(days=selected_days - 1)
    choices.append(Period('Current filters' if english else '当前筛选', start, focus_day or today, True))
    return choices


@dataclass
class Summary:
    period: Period
    total: Usage
    daily: dict
    models: list
    projects: int
    sessions: int
    active: int
    peak: date
    skipped: int


def summarize_report(data, period, model=None, project=None):
    if not period.filtered:
        model = project = None
    days = (period.end - period.start).days + 1
    total, daily, models = data.summarize(days, period.end, model, project=project)
    if not total.total:
        return None
    _, _, projects = data.summarize(days, period.end, model, 'project', project)
    _, _, sessions = data.summarize(days, period.end, model, 'session', project)
    return Summary(period, total, daily, [(name, row.total) for name, row in models.items()],
                   len(projects.keys() - {''}), len(sessions), sum(row.total > 0 for row in daily.values()),
                   max(daily, key=lambda day: daily[day].total), data.skipped)


@lru_cache(maxsize=96)
def font(size, bold=False, latin=False):
    folder = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    names = ['msyhbd.ttc' if bold else 'msyh.ttc', 'simhei.ttf', 'simsun.ttc']
    if latin:
        names.insert(0, 'segoeuib.ttf' if bold else 'segoeui.ttf')
    for name in names:
        if (folder / name).exists():
            return ImageFont.truetype(str(folder / name), size)
    return ImageFont.truetype('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf', size)


def render_report(report, english=False, dark=True, hide_models=False, demo=False):
    def tr(zh, en):
        return en if english else zh

    bg, ink, muted, line, accent = (
        ('#102336', '#f6fafc', '#a3bbce', '#294255', '#70e8c3') if dark else
        ('#f5f8f6', '#122a38', '#52697a', '#dbe5e1', '#007a68'))
    image = Image.new('RGB', (1080, 1440), bg)
    draw = ImageDraw.Draw(image)

    def text(x, y, value, size, color=ink, bold=False, right=False, width=940):
        value = str(value)
        face = font(size, bold, value.isascii())
        if draw.textlength(value, font=face) > width:
            while value and draw.textlength(value + '…', font=face) > width:
                value = value[:-1]
            value += '…'
        draw.text((x, y), value, fill=color, font=face, anchor='rm' if right else 'lm')

    def divider(y):
        draw.line((66, y, 1014, y), fill=line, width=2)

    total = report.total
    period = report.period
    draw.rectangle((0, 0, 1080, 425), fill='#082237')
    for i in range(36):
        points = []
        for x in range(634, 1082, 2):
            u = (x-634)/448
            y = 427 - u*195 + (i-18)*5*u + 86*math.sin(u*6.2 + i*.052)
            points.append((x, round(y)))
        draw.line(points, fill=(26, 86 + i*4, 107 + i*3), width=2)
    draw.rectangle((0, 426, 1080, 1439), fill=bg)
    draw.ellipse((68, 49, 104, 85), outline='#69f2c3', width=5)
    draw.line([(99, 80), (113, 94)], fill='#69f2c3', width=6)
    draw.line([(77, 66), (85, 73), (96, 60)], fill='white', width=3)
    text(129, 68, 'PathLens', 36, 'white', True)
    text(1014, 68, tr('模拟数据', 'DEMO DATA') if demo else 'CODEX  /  LOCAL', 24, '#8aead3', True, True)
    text(66, 163, tr('我的 AI 使用报告', 'My AI usage'), 53, 'white', True)
    text(66, 222, f'{period.title}    /    {period.start:%Y.%m.%d} – {period.end:%Y.%m.%d}', 25, '#b6cddc')
    digits = f'{total.total:,}'
    size = min(101, int(1070 / len(digits)))
    text(62, 322, digits, size, '#8bf6ce', True, width=800)
    text(68, 390, tr('累计 Token', 'TOTAL TOKENS'), 24, '#d2e2ed', True)

    stats = [(report.active, tr('有记录的天数', 'Active days')), (report.sessions, tr('会话', 'Sessions')),
             (report.projects, tr('工作目录', 'Work folders')),
             ('—' if total.cache_rate is None else f'{total.cache_rate:.1%}', tr('缓存输入占比', 'Cached input'))]
    for i, (number, label) in enumerate(stats):
        x = 66 + 243*i
        text(x, 500, number, 51, ink, True, width=218)
        text(x, 561, label, 25, muted)
    divider(622)
    annual = len(report.daily) > 31
    text(66, 681, tr('每月用量', 'Monthly tokens') if annual else tr('每日用量', 'Daily tokens'), 33, ink, True)
    peak = report.peak
    peak_text = f'{peak:%m/%d}    {report.daily[peak].total:,} Token'
    text(1014, 682, tr('单日峰值  ', 'Peak day  ') + peak_text, 25, accent, True, True, 635)
    bars = {}
    for day, counts in report.daily.items():
        key = day.replace(day=1) if annual else day
        bars[key] = bars.get(key, 0) + counts.total
    maximum = max(bars.values())
    tallest = list(bars.values()).index(maximum)
    step = 948 / len(bars)
    half = min(40, step * .33)
    for i, (day, value) in enumerate(bars.items()):
        x = 66 + step * (i+.5)
        h = max(5, round(143 * value / maximum))
        color = line if not value else accent if value == maximum else '#369e9d'
        draw.rounded_rectangle((x-half, 905-h, x+half, 905), radius=min(h//2, 8), fill=color)
        if value and (len(bars) <= 13 or i == tallest):
            short = str(value)
            for limit, suffix in [(10**9, 'B'), (10**6, 'M'), (1000, 'K')]:
                if value >= limit:
                    short = f'{value/limit:.3g}{suffix}'
                    break
            draw.text((min(980, max(100, x)), 883-h), short, font=font(19, latin=True), fill=muted, anchor='mm')
        if annual or len(bars) <= 10 or i % 5 == 0:
            label = day.strftime('%m' if annual else '%m/%d')
            if annual and day.month == 1 and period.start.year != day.year:
                label = day.strftime('%y/01')
            draw.text((x, 937), label, font=font(22, latin=True), fill=muted, anchor='mm')
    divider(986)
    text(66, 1039, tr('模型用量排行', 'Top models by tokens'), 33, ink, True)
    text(1014, 1039, tr('用量占比', 'Share'), 24, muted, right=True)
    for i, (model, count) in enumerate(report.models[:3]):
        y = 1107 + i*65
        name = tr(f'模型 {i+1}', f'Model {i+1}') if hide_models else model or tr('未知模型', 'Unknown')
        text(66, y, name, 28, ink, True, width=430)
        share = count/total.total
        draw.rounded_rectangle((528, y-9, 870, y+9), radius=9, fill=line)
        draw.rounded_rectangle((528, y-9, 528+max(3, int(342*share)), y+9), radius=8, fill=accent)
        text(1014, y, f'{share:.1%}', 29, ink, True, True)
    divider(1292)
    text(66, 1341, tr(f'输入  {total.inputs:,}     /     输出  {total.outputs:,}',
                      f'Input  {total.inputs:,}     /     Output  {total.outputs:,}'), 28, ink, True)
    recorded = [day for day, counts in report.daily.items() if counts.total]
    dates = f'{recorded[0]:%Y.%m.%d} – {recorded[-1]:%Y.%m.%d}'
    note = tr('本机用量记录  ', 'Local usage records  ') + dates
    if total.unclassified:
        note += tr(f'  未分类 {total.unclassified:,}', f'  Unclassified: {total.unclassified:,}')
    if report.skipped:
        note += tr(f'  扫描跳过 {report.skipped} 项', f'  Skipped: {report.skipped}')
    text(66, 1394, tr('示例报告 · 使用模拟数据', 'Sample report · simulated data') if demo else note, 22, muted)
    return image


def save_png(image, target):
    if target.suffix.lower() != '.png':
        raise ValueError('PNG required')
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as file:
        temp = Path(file.name)
    try:
        image.save(temp, format='PNG')
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
