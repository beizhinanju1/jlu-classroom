# -*- coding: utf-8 -*-
"""用本地模拟服务生成示例数据（调用真实抓取代码路径，等于一次端到端自检）。

    python scripts/build_demo.py            # 生成今天前后共 5 天
    python scripts/build_demo.py --days 3
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_kxjs  # noqa: E402
import mock_emap  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=5, help="从昨天开始连续生成多少天")
    args = ap.parse_args()

    fetch_kxjs.enable_utf8_stdout()
    today = dt.date.today()
    dates = [today + dt.timedelta(days=i) for i in range(-1, args.days - 1)]
    print(f"生成示例数据：{dates[0]} ~ {dates[-1]}\n")

    with mock_emap.MockServer(0) as srv:
        for d in dates:
            print(f"── {d} ──")
            fetch_kxjs.main([
                "--date", d.isoformat(),
                "--base", srv.base,
                "--cookie", "_WEU=mock",
                "--demo",
                "--workers", "6",
            ])
            print()

    print("完成。打开 看板.html 查看效果。")


if __name__ == "__main__":
    main()
