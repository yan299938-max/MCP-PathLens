"""Shared Windows control shapes and PathLens brand assets."""

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

from PIL import Image, ImageDraw, ImageTk


if sys.platform == 'win32':
    create_region = ctypes.windll.gdi32.CreateRoundRectRgn
    create_region.argtypes = [ctypes.c_int] * 6
    create_region.restype = wintypes.HANDLE
    set_region = ctypes.windll.user32.SetWindowRgn
    set_region.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
    delete_object = ctypes.windll.gdi32.DeleteObject
    delete_object.argtypes = [wintypes.HANDLE]


def rounded(widget, radius):
    if sys.platform == 'win32':
        diameter = round(2 * radius * widget.winfo_fpixels('1i') / 96)

        def resize(event):
            region = create_region(0, 0, event.width + 1, event.height + 1, diameter, diameter)
            if region and not set_region(widget.winfo_id(), region, True):
                delete_object(region)

        widget.bind('<Configure>', resize, add='+')
    return widget


def brand_image(size):
    with Image.open(Path(__file__).with_name('pathlens.ico')) as icon:
        return ImageTk.PhotoImage(icon.resize((size, size), Image.Resampling.LANCZOS))


def make_icon():
    icon = Image.new('RGBA', (512, 512))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((0, 0, 511, 511), radius=126, fill='#0b756e')
    draw.ellipse((70, 67, 384, 381), outline='white', width=36)
    draw.line((341, 338, 425, 422), fill='white', width=44)
    draw.ellipse((403, 400, 447, 444), fill='white')
    for left, top in [(148, 237), (209, 186), (270, 140)]:
        draw.rounded_rectangle((left, top, left + 36, 290), radius=17, fill='#84ffe2')
    sizes = [(size, size) for size in (16, 24, 32, 48, 64, 128, 256)]
    icon.save(Path(__file__).with_name('pathlens.ico'), sizes=sizes)


if __name__ == '__main__':
    make_icon()
