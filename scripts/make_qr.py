#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成分享用二维码海报（PNG），方便发群/发朋友圈。

用法：
  python scripts/make_qr.py
  python scripts/make_qr.py --url https://example.com/ --out share-qr.png

依赖：qrcode（已装在 C:\\Users\\32843\\.workbuddy\\binaries\\python\\libs\\pyextra）、Pillow
"""
import argparse
import os
import sys

EXTRA = r"C:\Users\32843\.workbuddy\binaries\python\libs\pyextra"
if os.path.isdir(EXTRA):
    sys.path.insert(0, EXTRA)

import qrcode  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
DEFAULT_URL = "https://beizhinanju1.github.io/jlu-notices/classroom/"


def font(size, bold=True):
    path = FONT_BOLD if bold else FONT_REG
    return ImageFont.truetype(path, size)


def centered(draw, y, text, f, fill):
    w = draw.textlength(text, font=f)
    draw.text(((W - w) / 2, y), text, font=f, fill=fill)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--out", default=os.path.join(BASE, "share-qr.png"))
    ap.add_argument("--title", default="吉大空教室看板")
    ap.add_argument("--sub", default="六大校区 · 60 栋教学楼 · 扫码即看")
    ap.add_argument("--accent", default="14,159,110", help='顶部色条 "r,g,b"')
    args = ap.parse_args()
    accent = tuple(int(x) for x in args.accent.split(","))

    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M,
                       box_size=12, border=2)
    qr.add_data(args.url)
    qr.make(fit=True)
    qimg = qr.make_image(fill_color=(15, 23, 42), back_color="white").convert("RGB")

    global W
    W = 760
    qs = 600
    qimg = qimg.resize((qs, qs), Image.NEAREST)

    H = 940
    canvas = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(canvas)

    d.rectangle([0, 0, W, 8], fill=accent)

    centered(d, 54, args.title, font(46), (15, 23, 42))
    centered(d, 122, args.sub, font(24, bold=False), (100, 116, 139))

    canvas.paste(qimg, ((W - qs) // 2, 190))

    # 说明 + 网址
    centered(d, 828, "微信 / QQ 扫一扫，或在浏览器打开下面地址", font(22, bold=False), (100, 116, 139))
    url_f = font(21, bold=False)
    shown = args.url.replace("https://", "")
    centered(d, 866, shown, url_f, (29, 78, 216))

    canvas.save(args.out, "PNG")
    print("已生成", args.out, canvas.size)


if __name__ == "__main__":
    main()
