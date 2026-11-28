# -*- coding: utf-8 -*-
"""抓取吉林大学教务系统「空闲教室」，生成多校区看板数据。

用法：
    python scripts/fetch_kxjs.py --date today --days 5
    python scripts/fetch_kxjs.py --date 2026-11-30 --cookie-file cookie.txt
    python scripts/fetch_kxjs.py --probe --cookie-file cookie.txt
    python scripts/fetch_kxjs.py --check --cookie-file cookie.txt

校区与教学楼的收录范围由 data/buildings.json 决定（白名单，已排除体育场馆、
纯实验室、医院、门市等非上课场所）。

产出：
    data/snapshots/<日期>.json   单日快照（六校区全部教学楼）
    data/board-data.js           看板直接读取的数据包

房间用定长元组压缩以控制体积：[楼栋代码, 教室名, 类型, 座位数, 12位空闲串]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import emap  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SNAPSHOTS = DATA / "snapshots"
CATALOG = DATA / "buildings.json"

WEEKDAY_CN = "一二三四五六日"
BUNDLE_DAYS = 7


# ---------------------------------------------------------------- 工具
def enable_utf8_stdout():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def guess_term(d: dt.date) -> str:
    """9 月—次年 1 月 = 第 1 学期；2—8 月 = 第 2 学期。"""
    y, m = d.year, d.month
    if m >= 9:
        return f"{y}-{y + 1}-1"
    if m == 1:
        return f"{y - 1}-{y}-1"
    return f"{y - 1}-{y}-2"


def natural_key(s: str):
    import re
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


def _check_cookie(text: str) -> str:
    """挡一下典型误操作：把整页源码存进来、或者只存了半行。"""
    t = (text or "").strip()
    if t.lower().startswith("<") or "<html" in t[:400].lower() or "window._jw_init_config" in t.lower():
        raise SystemExit(
            "cookie.txt 里存的是网页源码，不是 Cookie。\n"
            "Cookie 在浏览器开发者工具的「网络 → 请求标头」里，是一行 a=b; c=d 的文本。"
        )
    if "=" not in t:
        raise SystemExit(
            "cookie.txt 内容不像 Cookie（没有 name=value）。\n"
            "应当形如：EMAP_LANG=zh; _WEU=xxxxxxxx"
        )
    return t


def read_cookie(args) -> str:
    if args.cookie:
        return _check_cookie(args.cookie)
    candidates = [args.cookie_file] if args.cookie_file else []
    candidates += [ROOT / "cookie.txt", Path.cwd() / "cookie.txt"]
    for c in candidates:
        p = Path(c)
        if p and p.exists():
            text = p.read_text(encoding="utf-8", errors="ignore").strip()
            if text:
                return _check_cookie(text)
    if os.environ.get("JLU_COOKIE"):
        return _check_cookie(os.environ["JLU_COOKIE"])
    raise SystemExit(
        "没有拿到 Cookie。\n"
        "  1) 浏览器登录 https://iedu.jlu.edu.cn\n"
        "  2) F12 → 网络(Network) → 刷新页面 → 点第一个请求 → 「请求标头」里的 Cookie 整行复制\n"
        "  3) 粘贴保存为项目根目录下的 cookie.txt（或 --cookie \"...\" 传入）"
    )


def load_catalog() -> dict:
    if not CATALOG.exists():
        raise SystemExit(f"缺少校区配置：{CATALOG}（请保留 data/buildings.json）")
    return json.loads(CATALOG.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 抓取
def fetch_period(session: emap.Session, *, campus_code, date, period, term, retries=2):
    """查某一节全校区有哪些空教室（实测一次就返回全量）。"""
    form = {
        "XXXQDM": campus_code,
        "KXRQ": date,
        "KSJC": str(period),
        "JSJC": str(period),
    }
    if term:
        form["XNXQDM"] = term
    last = None
    for attempt in range(retries + 1):
        try:
            return session.query_rows(form)
        except emap.NotLoggedIn:
            raise
        except emap.EmapError as e:
            last = e
            time.sleep(0.6 * (attempt + 1))
    raise last  # type: ignore[misc]


def collect_campus(session, campus, date, term, workers=6):
    """抓一个校区一天的数据，按白名单楼栋过滤。返回 (rooms, 命中楼栋数)。"""
    code_to_name = {b["code"]: b["name"] for b in campus["buildings"]}
    per_period = {}

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(fetch_period, session, campus_code=campus["code"], date=date,
                        period=p, term=term): p
            for p in range(1, 13)
        }
        for fut in as_completed(futures):
            p = futures[fut]
            try:
                per_period[p] = fut.result()
            except emap.NotLoggedIn:
                raise
            except emap.EmapError as e:
                print(f"    ! {campus['name']} 第 {p} 节查询失败：{e}")
                per_period[p] = []

    rooms = {}
    for p, rows in per_period.items():
        for raw in rows:
            if not isinstance(raw, dict):
                continue
            bcode = str(raw.get("JXLDM") or "").strip()
            if bcode not in code_to_name:
                continue
            room = emap.room_from_row(raw)
            if not room:
                continue
            key = (bcode, room["name"])
            item = rooms.get(key)
            if item is None:
                item = {
                    "building_code": bcode,
                    "name": room["name"],
                    "kind": room["kind"],
                    "seats": room["seats"],
                    "free": [0] * 12,
                }
                rooms[key] = item
            item["free"][p - 1] = 1
    return rooms


# ---------------------------------------------------------------- 落盘
def build_snapshot(per_campus, *, date, term, campuses, demo, elapsed):
    """per_campus: [(campus_dict, rooms_dict)]"""
    d = dt.date.fromisoformat(date)
    used_buildings = []
    rows = []
    for campus, rooms in per_campus:
        order = {b["code"]: i for i, b in enumerate(campus["buildings"])}
        for b in campus["buildings"]:
            n = sum(1 for k in rooms if k[0] == b["code"])
            if n == 0:
                continue
            item = {
                "code": b["code"], "name": b["name"], "campus": campus["name"],
                "campus_code": campus["code"], "short": campus.get("short", campus["name"]),
                "default": bool(b.get("default")), "rooms": n,
            }
            if b.get("alias"):
                item["alias"] = b["alias"]
            used_buildings.append(item)
        for (bcode, _name), r in sorted(
                rooms.items(), key=lambda kv: (order.get(kv[0][0], 99), natural_key(kv[0][1]))):
            rows.append([
                bcode,
                r["name"],
                r["kind"],
                r["seats"],
                "".join(str(x) for x in r["free"]),
            ])

    return {
        "meta": {
            "date": date,
            "weekday": d.isoweekday(),
            "weekday_cn": WEEKDAY_CN[d.isoweekday() - 1],
            "term": term,
            "fetched_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "source": "https://iedu.jlu.edu.cn/jwapp/sys/kxjas/*default/index.do#/kxjscx",
            "demo": bool(demo),
            "elapsed_sec": round(elapsed, 1),
            "periods": emap.PERIODS,
            "campuses": [{"code": c["code"], "name": c["name"],
                          "short": c.get("short", c["name"])} for c in campuses],
            "buildings": used_buildings,
        },
        "rooms": rows,
    }


def write_snapshot(snapshot):
    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    date = snapshot["meta"]["date"]
    path = SNAPSHOTS / f"{date}.json"
    path.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")),
                    encoding="utf-8")
    return path


def write_bundle(limit: int = BUNDLE_DAYS):
    """汇总最近 N 天，写成看板可直接 <script> 引入的数据包。"""
    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    bundle = {}
    files = sorted(SNAPSHOTS.glob("*.json"), key=lambda p: p.stem, reverse=True)
    for f in files[:limit]:
        try:
            bundle[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, ValueError):
            continue
    js = (
        "// 由 scripts/fetch_kxjs.py 自动生成，请勿手工编辑\n"
        "window.BOARD_DATA = "
        + json.dumps({"generated": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                      "snapshots": bundle}, ensure_ascii=False, separators=(",", ":"))
        + ";\n"
    )
    out = DATA / "board-data.js"
    out.write_text(js, encoding="utf-8")
    return out, len(bundle)


def _width(s: str) -> int:
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def _pad(s: str, width: int) -> str:
    return s + " " * max(0, width - _width(s))


def print_summary(snapshot):
    rooms = snapshot["rooms"]
    meta = snapshot["meta"]
    print(f"\n{meta['date']} 周{meta['weekday_cn']} · {meta['term']} · 共 {len(rooms)} 间教室"
          f"（{len(meta['buildings'])} 栋楼 / {len(meta['campuses'])} 个校区）")
    total_free = sum(1 for r in rooms if "1" in r[4])
    print(f"其中当天至少有 1 节空闲的教室：{total_free} 间")
    by_campus = {}
    for b in meta["buildings"]:
        by_campus.setdefault(b["campus"], []).append(b)
    for campus, bs in by_campus.items():
        print(f"  {campus}：{len(bs)} 栋 · {sum(b['rooms'] for b in bs)} 间 — "
              + "、".join(f"{b['name']}({b['rooms']})" for b in bs))


# ---------------------------------------------------------------- 入口
def main(argv=None):
    enable_utf8_stdout()
    ap = argparse.ArgumentParser(description="抓取吉大空闲教室并生成多校区看板数据")
    ap.add_argument("--date", default="today", help="日期 YYYY-MM-DD 或 today")
    ap.add_argument("--days", type=int, default=1, help="从 --date 起连续抓几天，默认 1")
    ap.add_argument("--check", action="store_true", help="只验证 Cookie 是否有效，不抓数据")
    ap.add_argument("--cookie", help="浏览器里复制的 Cookie 字符串")
    ap.add_argument("--cookie-file", help="存放 Cookie 的文本文件")
    ap.add_argument("--term", help="学年学期代码，如 2026-2027-1（默认按日期推断）")
    ap.add_argument("--campus", default="all", help="校区代码，逗号分隔；all=全部（默认）")
    ap.add_argument("--buildings", help="只抓这些楼（按配置里的名字），逗号分隔")
    ap.add_argument("--base", default=emap.HOST, help="服务地址（调试用）")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--demo", action="store_true", help="标记为示例数据")
    ap.add_argument("--probe", action="store_true", help="只探测接口与字典，不抓数据")
    args = ap.parse_args(argv)

    try:
        start = dt.date.today() if args.date == "today" else dt.date.fromisoformat(args.date)
    except ValueError:
        raise SystemExit(f"日期格式不对：{args.date}（应为 YYYY-MM-DD 或 today）")
    span = max(1, min(31, args.days))
    date_list = [(start + dt.timedelta(days=i)).isoformat() for i in range(span)]

    cookie = read_cookie(args)
    session = emap.Session(cookie, base=args.base)
    print(f"· 目标 {date_list[0]} 起 {span} 天")
    print("· 进入 kxjas 应用 …", end="", flush=True)
    session.enter_app()
    print(" OK")

    if args.check:
        print("✓ 登录态有效，Cookie 可用。")
        return 0

    catalog = load_catalog()
    campuses_all = catalog["campuses"]

    if args.probe:
        print("· 读取教学楼字典 …", end="", flush=True)
        try:
            jxl = session.fetch_dict("JXLDM")
            print(f" OK（{len(jxl)} 个）")
        except emap.EmapError as e:
            print(f" 失败：{e}")
            jxl = []
        print("· 读取校区字典 …", end="", flush=True)
        try:
            xq = session.fetch_dict("XXXQDM")
            print(f" OK（{', '.join(d['name'] for d in xq)}）")
        except emap.EmapError as e:
            print(f" 失败：{e}")
            xq = []
        code2name = {d["code"]: d["name"] for d in jxl}
        print("\n白名单楼栋核对：")
        for c in campuses_all:
            print(f"  [{c['name']}]")
            for b in c["buildings"]:
                real = code2name.get(b["code"])
                mark = "✓" if real else "×"
                print(f"    {mark} {b['code']:<12} {b['name']:<14} {real or '（字典里没有这个代码）'}")
        return 0

    # 选择校区
    want = (args.campus or "all").strip()
    if want.lower() == "all":
        campuses = campuses_all
    else:
        codes = {x.strip() for x in want.split(",") if x.strip()}
        campuses = [c for c in campuses_all if c["code"] in codes]
        if not campuses:
            raise SystemExit(f"没有匹配的校区：{want}（可用：{', '.join(c['code'] for c in campuses_all)}）")

    # 可选：只抓部分楼
    only = None
    if args.buildings:
        only = {x.strip() for x in args.buildings.split(",") if x.strip()}
        for c in campuses:
            c["buildings"] = [b for b in c["buildings"] if b["name"] in only]
        campuses = [c for c in campuses if c["buildings"]]
        if not campuses:
            raise SystemExit("指定的楼栋都不在配置里。")

    print(f"· 校区：{'、'.join(c['name'] for c in campuses)}")
    print(f"· 教学楼：{sum(len(c['buildings']) for c in campuses)} 栋")

    done = []
    try:
        for date in date_list:
            d = dt.date.fromisoformat(date)
            term = args.term or guess_term(d)
            print(f"\n· {date} 周{WEEKDAY_CN[d.isoweekday() - 1]} · 学期 {term or '不限'}")
            t0 = time.time()
            per_campus = []
            for c in campuses:
                print(f"  └ {c['name']} …", end="", flush=True)
                rooms = collect_campus(session, c, date, term, args.workers)
                per_campus.append((c, rooms))
                print(f" {len(rooms)} 间")
            if not any(rooms for _, rooms in per_campus) and term:
                print("· 没拿到数据，去掉学期参数重试一次 …")
                term = ""
                per_campus = []
                for c in campuses:
                    rooms = collect_campus(session, c, date, term, args.workers)
                    per_campus.append((c, rooms))
            snapshot = build_snapshot(per_campus, date=date, term=term, campuses=campuses,
                                     demo=args.demo, elapsed=time.time() - t0)
            write_snapshot(snapshot)
            done.append(date)
            print_summary(snapshot)
            write_bundle()
    except emap.NotLoggedIn as e:
        print(f"\n× 登录态失效：{e}")
        if done:
            print(f"  已保存 {len(done)} 天：{', '.join(done)}；换新 Cookie 后重跑即可补齐。")
            write_bundle()
        raise SystemExit(2)

    out, n = write_bundle()
    size_mb = out.stat().st_size / 1024 / 1024
    print(f"\n已写出 {out.relative_to(ROOT)}（{n} 天，{size_mb:.2f} MB）。打开 index.html 即可查看。")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except emap.NotLoggedIn as e:
        print(f"\n× 登录态失效：{e}")
        print("更新 Cookie：浏览器登录 https://iedu.jlu.edu.cn → F12 → 网络 → 刷新 →")
        print("            复制请求头里的 Cookie 整行 → 粘贴覆盖 cookie.txt → 重跑本脚本。")
        raise SystemExit(2)
    except emap.EmapError as e:
        print(f"\n接口出错：{e}")
        print("先跑 --probe 看看接口是否可达；学校的接口地址/参数偶尔会调整。")
        raise SystemExit(3)
    except KeyboardInterrupt:
        print("\n已中断。")
        raise SystemExit(130)
