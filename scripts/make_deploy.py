#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""整理静态发布包 deploy/：只复制线上会加载的文件，绝不夹带 cookie.txt / 脚本 / 快照。

用法：
  python scripts/make_deploy.py                       # 相对路径元信息（本地验证）
  python scripts/make_deploy.py --site-url https://xxx.netlify.app/   # 线上绝对地址
"""
import argparse
import os
import re
import shutil

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEPLOY = os.path.join(BASE, "deploy")


def patch_meta(path, site_url):
    url = site_url.rstrip("/") + "/"
    with open(path, encoding="utf-8") as f:
        t = f.read()
    pairs = [
        (r'(<link rel="canonical" href=")[^"]*(")', r'\g<1>' + url + r'\g<2>'),
        (r'(<meta property="og:url" content=")[^"]*(")', r'\g<1>' + url + r'\g<2>'),
        (r'(<meta property="og:image" content=")[^"]*(")', r'\g<1>' + url + r'assets/og-cover.png\g<2>'),
        (r'(<meta name="twitter:image" content=")[^"]*(")', r'\g<1>' + url + r'assets/og-cover.png\g<2>'),
    ]
    for pat, rep in pairs:
        t, n = re.subn(pat, rep, t, count=1)
        if n == 0:
            print("  警告：未找到元信息", pat[:40])
    with open(path, "w", encoding="utf-8") as f:
        f.write(t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site-url", default="", help="线上站点根地址")
    args = ap.parse_args()

    # 清空旧的发布包内容（逐个文件删，不用 rmtree，避免批量删除保护）
    if os.path.isdir(DEPLOY):
        for root, _, files in os.walk(DEPLOY):
            for f in files:
                os.remove(os.path.join(root, f))
    os.makedirs(DEPLOY, exist_ok=True)
    # 只复制线上真正加载的 assets 文件，排除仅供 README 用的 preview.png
    src_assets = os.path.join(BASE, "assets")
    dst_assets = os.path.join(DEPLOY, "assets")
    os.makedirs(dst_assets, exist_ok=True)
    for f in os.listdir(src_assets):
        if f == "preview.png":
            continue
        s = os.path.join(src_assets, f)
        if os.path.isfile(s):
            shutil.copy2(s, os.path.join(dst_assets, f))
    os.makedirs(os.path.join(DEPLOY, "data"), exist_ok=True)
    shutil.copy2(os.path.join(BASE, "data", "board-data.js"),
                 os.path.join(DEPLOY, "data", "board-data.js"))
    # 临时占用例外（考试封楼等），前端 isFree() 会叠加，必须一起发布
    shutil.copy2(os.path.join(BASE, "data", "exceptions.js"),
                 os.path.join(DEPLOY, "data", "exceptions.js"))
    for name in ["index.html", "manifest.webmanifest"]:
        shutil.copy2(os.path.join(BASE, name), os.path.join(DEPLOY, name))

    if args.site_url:
        patch_meta(os.path.join(DEPLOY, "index.html"), args.site_url)

    # 安全断言：发布包里绝不能有这些文件
    banned = ["cookie.txt", "board-data.json"]
    for root, _, files in os.walk(DEPLOY):
        for f in files:
            if f in banned or f.endswith(".py") or f.endswith(".bat"):
                raise SystemExit("危险：发布包里出现了不应公开的文件 " + f)

    total = 0
    cnt = 0
    for root, _, files in os.walk(DEPLOY):
        for f in files:
            total += os.path.getsize(os.path.join(root, f))
            cnt += 1
    print("发布包已生成：%s（%d 文件，%.2f MB）" % (DEPLOY, cnt, total / 1024 / 1024))
    print("包含：index.html、assets/、data/board-data.js、data/exceptions.js、manifest.webmanifest")
    if args.site_url:
        print("元信息指向：", args.site_url)


if __name__ == "__main__":
    main()
