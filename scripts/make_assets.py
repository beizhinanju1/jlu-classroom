#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成图标与社交分享封面（Pillow，无需联网）。

产物：
  assets/icon-192.png / icon-512.png   PWA / 主屏图标
  assets/og-cover.png                  微信、QQ、Twitter 链接预览图（1200×630）

用法：python scripts/make_assets.py
"""
import os
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(BASE_DIR, "assets")
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"


def font(size, bold=True):
    path = FONT_BOLD if bold and os.path.exists(FONT_BOLD) else FONT_REG
    return ImageFont.truetype(path, size)


def gradient(size, top, bottom):
    w, h = size
    img = Image.new("RGB", size, top)
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        d.line([(0, y), (w, y)], fill=c)
    return img


def round_mask(size, radius):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    return mask


def make_icon(size, path):
    img = gradient((size, size), (6, 95, 70), (14, 159, 110)).convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    f = font(int(size * 0.5))
    text = "空"
    box = d.textbbox((0, 0), text, font=f)
    tw, th = box[2] - box[0], box[3] - box[1]
    d.text(((size - tw) / 2 - box[0], (size - th) / 2 - box[1]), text, font=f, fill="white")
    img.putalpha(round_mask((size, size), int(size * 0.22)))
    img.save(path, "PNG")
    print("wrote", os.path.relpath(path, BASE_DIR), img.size)


def make_cover(path):
    W, H = 1200, 630
    img = gradient((W, H), (8, 62, 52), (14, 130, 96)).convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")

    d.text((72, 62), "吉大空教室看板", font=font(74), fill="white")
    d.text((76, 168), "六大校区 · 60 栋教学楼 · 12 节时间轴",
           font=font(30, bold=False), fill=(210, 245, 230))

    # 中间画一个 4×12 的小矩阵示意
    bx, by, cw, ch, gap = 90, 300, 22, 22, 8
    for col in range(4):
        x0 = bx + col * (4 * (cw + gap) + 26)
        d.rounded_rectangle([x0 - 10, by - 30, x0 + 4 * (cw + gap) + 2, by + 3 * (ch + gap) + 4],
                            radius=10, fill=(255, 255, 255, 18))
        d.text((x0, by - 58), ["前卫·逸夫楼", "南岭·逸夫楼", "新民·一教", "朝阳·地质宫"][col],
               font=font(20), fill=(230, 250, 240))
        for r in range(3):
            for c in range(4):
                free = ((col * 7 + r * 3 + c * 5) % 5) < 2
                color = (34, 197, 130, 235) if free else (255, 255, 255, 92)
                d.rounded_rectangle([x0 + c * (cw + gap), by + r * (ch + gap),
                                     x0 + c * (cw + gap) + cw, by + r * (ch + gap) + ch],
                                    radius=5, fill=color)

    d.text((76, 520), "前卫 · 南岭 · 新民 · 朝阳 · 南湖 · 和平 ｜ 非官方整理，数据以教务系统为准",
           font=font(21, bold=False), fill=(170, 220, 200))
    img.convert("RGB").save(path, "PNG")
    print("wrote", os.path.relpath(path, BASE_DIR), img.size)


def main():
    os.makedirs(ASSETS, exist_ok=True)
    make_icon(192, os.path.join(ASSETS, "icon-192.png"))
    make_icon(512, os.path.join(ASSETS, "icon-512.png"))
    make_cover(os.path.join(ASSETS, "og-cover.png"))


if __name__ == "__main__":
    main()
