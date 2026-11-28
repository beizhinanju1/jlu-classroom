# -*- coding: utf-8 -*-
"""交互式菜单：给不想背命令行的人用。

    双击 抓取数据.bat 即可，或者 python scripts/menu.py
"""

from __future__ import annotations

import datetime as dt
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
COOKIE = ROOT / "cookie.txt"
STALE_SEC = 6 * 3600


def hr():
    print("─" * 56)


# ---------------------------------------------------------------- Cookie
def cookie_status():
    """返回 (是否就绪, 给人看的一句话)。"""
    if not COOKIE.exists():
        return False, "还没有 cookie.txt（选 1 或 2 会告诉你怎么弄）"
    text = COOKIE.read_text(encoding="utf-8", errors="ignore").strip()
    if not text:
        return False, "cookie.txt 是空的"
    st = COOKIE.stat()
    sec = max(0.0, time.time() - st.st_mtime)
    if sec < 60:
        age = "刚刚"
    elif sec < 3600:
        age = f"{int(sec // 60)} 分钟前"
    elif sec < 86400:
        age = f"{sec / 3600:.1f} 小时前"
    else:
        age = f"{int(sec // 86400)} 天前"
    stamp = dt.datetime.fromtimestamp(st.st_mtime).strftime("%m-%d %H:%M")
    return True, f"cookie.txt 已就绪 · {stamp} 更新（{age}）"


def cookie_is_stale() -> bool:
    if not COOKIE.exists():
        return False
    return (time.time() - COOKIE.stat().st_mtime) > STALE_SEC


def run(args) -> int:
    return subprocess.call([PY, str(ROOT / "scripts" / "fetch_kxjs.py")] + args, cwd=str(ROOT))


def open_board():
    p = ROOT / "index.html"
    if not p.exists():
        print("找不到 index.html，文件不完整。")
        return
    print(f"打开 {p.name} …")
    webbrowser.open(p.as_uri())


# ---------------------------------------------------------------- 操作
def need_cookie_help():
    hr()
    print("还差一步：需要教务系统的登录态（Cookie）。")
    print()
    print("  1. 浏览器打开 https://iedu.jlu.edu.cn 并登录")
    print("  2. 按 F12 → 「网络 / Network」→ 按 F5 刷新一次页面")
    print("  3. 点列表里第一条请求 →「标头」→「请求标头」里找 Cookie: 整行复制")
    print("  4. 回菜单选 6，记事本里 Ctrl+A 全选删掉，粘贴新的，Ctrl+S 保存后关掉")
    print()
    print("cookie.txt 只在你自己电脑上，脚本不会上传；失效了换一份就行。")
    hr()


def update_cookie():
    hr()
    print("更新 Cookie —— 会打开记事本，照着做：")
    print()
    print("  1. 浏览器登着 https://iedu.jlu.edu.cn（掉登录了就重新登）")
    print("  2. F12 →「网络 / Network」→ 按 F5 刷新页面（不刷列表是空的）")
    print("  3. 点第一条请求（一般叫 index.do）→「标头」→ 往下找「请求标头」")
    print("  4. 找到 Cookie: 那行，右键 → 复制值（整行复制也行，脚本认得）")
    print("  5. 记事本里 Ctrl+A 全选 → Delete → Ctrl+V 粘贴 → Ctrl+S 保存 → 关掉")
    print()
    print("  要点：整份覆盖，不要把新旧两份叠在一起。")
    hr()
    input("按回车打开记事本…")

    if not COOKIE.exists():
        COOKIE.write_text("", encoding="utf-8")
    subprocess.call(["notepad.exe", str(COOKIE)])

    print()
    ok, msg = cookie_status()
    print(msg)
    if not ok:
        print("没粘进去？再来一次，或直接把内容存成 cookie.txt。")
        input("回车返回菜单…")
        return
    if input("验证一下这份 Cookie 能不能用？(Y/n) ").strip().lower() != "n":
        print()
        code = run(["--check"])
        print()
        if code == 0:
            print("✓ 可以用。回菜单选 1 就能抓数据了。")
        else:
            print("✗ 这份不通。常见原因：")
            print("  · 复制的是响应头或网页源码，不是「请求标头」里的 Cookie")
            print("  · 只复制了一部分（_WEU 那一长串要完整）")
            print("  · 浏览器那边已经退出登录了，重新登一次再复制")
    input("回车返回菜单…")


def fetch(date: str, days: int = 1):
    if not cookie_status()[0]:
        need_cookie_help()
        input("回车返回菜单…")
        return
    code = run(["--date", date, "--days", str(days)])
    print()
    if code == 0:
        if input("抓完了，现在打开看板？(Y/n) ").strip().lower() != "n":
            open_board()
    elif code == 2:
        print("Cookie 过期了 —— 这不是出错，重新换一份就行。")
        if input("现在更新？(Y/n) ").strip().lower() != "n":
            update_cookie()
            return
    else:
        print("抓取失败，原因见上面几行。")
    input("回车返回菜单…")


# ---------------------------------------------------------------- 主循环
def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    while True:
        print()
        print("  吉大空教室看板 · 数据工具")
        hr()
        print("  1  抓取今天的空闲教室")
        print("  2  抓取指定日期（可连续多天）")
        print("  3  打开看板")
        print("  4  生成示例数据（不需要账号，先看效果）")
        print("  5  检查登录态 / 查看校区与楼栋代码")
        print("  6  更新 Cookie（打开记事本粘贴新的）")
        print("  0  退出")
        hr()
        ok, msg = cookie_status()
        print("  状态：" + msg)
        if ok and cookie_is_stale():
            print("        超过 6 小时没换了；抓不动就选 6 换一份。")
        print()

        try:
            choice = input("  选择 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return

        if choice == "0":
            return
        elif choice == "1":
            fetch(dt.date.today().isoformat())
        elif choice == "2":
            d = input("  开始日期（YYYY-MM-DD，回车=明天）: ").strip()
            if not d:
                d = (dt.date.today() + dt.timedelta(days=1)).isoformat()
            try:
                dt.date.fromisoformat(d)
            except ValueError:
                print("  日期格式不对。")
                input("  回车继续…")
                continue
            raw = input("  连续抓几天？（回车=1）: ").strip()
            try:
                n = max(1, min(31, int(raw))) if raw else 1
            except ValueError:
                n = 1
            fetch(d, n)
        elif choice == "3":
            open_board()
        elif choice == "4":
            subprocess.call([PY, str(ROOT / "scripts" / "build_demo.py")], cwd=str(ROOT))
            print()
            if input("  示例数据已生成，打开看板？(Y/n) ").strip().lower() != "n":
                open_board()
            input("  回车返回菜单…")
        elif choice == "5":
            if not cookie_status()[0]:
                need_cookie_help()
                input("  回车返回菜单…")
                continue
            print()
            code = run(["--check"])
            print()
            if code == 0 and input("  要看完整的楼栋/校区代码表吗？(y/N) ").strip().lower() == "y":
                run(["--probe", "--date", dt.date.today().isoformat()])
            elif code != 0:
                print("  登录态不通，选 6 更新 Cookie。")
            input("  回车返回菜单…")
        elif choice == "6":
            update_cookie()


if __name__ == "__main__":
    main()
