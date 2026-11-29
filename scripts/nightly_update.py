#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""夜间顺手更新空教室看板：Cookie 有效才抓，失效则优雅跳过。

由 jlu-notices 的每晚定时任务调用。教务系统会话通常几小时就过期，
所以 Cookie 失效是常态，本脚本绝不因此中断通知站流程，也不伪造成功。

stdout 末行约定：
  CLASSROOM_OK    —— 抓取并发布成功
  CLASSROOM_SKIP  —— Cookie 缺失/失效，本次跳过（需北枳提供新 Cookie）
  CLASSROOM_FAIL  —— Cookie 有效但抓取或发布失败

用法：
  python scripts/nightly_update.py
"""
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
COOKIE = os.path.join(BASE, "cookie.txt")


def run(script, *args):
    path = os.path.join(BASE, "scripts", script)
    return subprocess.run([PY, path] + list(args), cwd=BASE)


def main():
    if not os.path.isfile(COOKIE):
        print("CLASSROOM_SKIP: cookie.txt 不存在，跳过空教室更新。")
        return 0

    # 1) 先验登录态，失效就直接跳过，不浪费时间也绝不误判
    r = run("fetch_kxjs.py", "--check", "--cookie-file", "cookie.txt")
    if r.returncode != 0:
        print("CLASSROOM_SKIP: 教务 Cookie 已失效，跳过空教室更新。"
              "需要北枳在浏览器重新登录 iedu.jlu.edu.cn 并复制 Cookie 覆盖 cookie.txt。")
        return 0

    # 2) 抓今天起 7 天，六校区全部教学楼
    r = run("fetch_kxjs.py", "--date", "today", "--days", "7",
            "--cookie-file", "cookie.txt")
    if r.returncode != 0:
        print("CLASSROOM_FAIL: 抓取失败（Cookie 有效但接口/解析出错），通知站流程不受影响。")
        return 0

    # 3) 打包 + 提交 + 推送到 jlu-classroom 仓库的 docs/
    r = run("publish_pages.py")
    if r.returncode != 0:
        print("CLASSROOM_FAIL: 发布失败，通知站流程不受影响。")
        return 0

    print("CLASSROOM_OK: 空教室看板已更新并发布："
          "https://beizhinanju1.github.io/jlu-classroom/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
