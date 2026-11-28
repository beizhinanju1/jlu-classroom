# -*- coding: utf-8 -*-
"""本地模拟的 EMAP 教务服务。

用途：没有教务系统账号 / 会话过期时，也能把「抓取 → 快照 → 看板」整条链路跑通，
      顺便当作端到端测试（返回结构、字段名、翻页、节次语义都与真实接口一致）。

    python scripts/mock_emap.py --port 8899
    python scripts/fetch_kxjs.py --base http://127.0.0.1:8899 --date 2026-10-23 \
        --cookie "_WEU=mock" --demo

模拟的排课规律（按日期做种子，同一天结果稳定）：
  · 上午、下午排课多，晚上少；周末明显更空
  · 大教室更容易被占用；少量教室设为「自习室」几乎全天可用
  · 少数教室整天满课，用于验证「不返回 = 全占用」的展示逻辑
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import re
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PERIODS = [
    {"n": 1, "from": "08:00", "to": "08:45"},
    {"n": 2, "from": "08:55", "to": "09:40"},
    {"n": 3, "from": "10:00", "to": "10:45"},
    {"n": 4, "from": "10:55", "to": "11:40"},
    {"n": 5, "from": "13:30", "to": "14:15"},
    {"n": 6, "from": "14:25", "to": "15:10"},
    {"n": 7, "from": "15:30", "to": "16:15"},
    {"n": 8, "from": "16:25", "to": "17:10"},
    {"n": 9, "from": "18:20", "to": "19:05"},
    {"n": 10, "from": "19:05", "to": "19:50"},
    {"n": 11, "from": "20:00", "to": "20:45"},
    {"n": 12, "from": "20:45", "to": "21:30"},
]

CAMPUS = [{"DM": "01", "MC": "前卫南区"}, {"DM": "02", "MC": "前卫北区"},
          {"DM": "03", "MC": "南岭校区"}, {"DM": "04", "MC": "新民校区"}]

BUILDINGS = [
    {"DM": "B01", "MC": "逸夫教学楼", "alias": "逸夫楼"},
    {"DM": "B02", "MC": "敬信教学楼", "alias": "敬信楼"},
    {"DM": "B03", "MC": "李四光教学楼", "alias": "李四光楼"},
    {"DM": "B04", "MC": "第三教学楼", "alias": "第三教学楼"},
    {"DM": "B05", "MC": "经信教学楼", "alias": "经信楼"},
]

LAYOUT = {
    "逸夫楼": [("1", 8), ("2", 8), ("3", 8), ("4", 6)],
    "敬信楼": [("1", 6), ("2", 6), ("3", 6), ("4", 6)],
    "李四光楼": [("1", 8), ("2", 8), ("3", 6), ("4", 4)],
    "第三教学楼": [("1", 10), ("2", 10), ("3", 8), ("4", 6), ("5", 4)],
}


def make_roster():
    rooms = []
    for b in BUILDINGS:
        alias = b["alias"]
        if alias not in LAYOUT:
            continue
        for floor, count in LAYOUT[alias]:
            for i in range(1, count + 1):
                no = f"{floor}{i:02d}"
                big = i == 1 and floor in ("1", "2")
                seats = 200 if big else (120 if i <= 3 else 72)
                kind = "多媒体" if not big else "阶梯教室"
                rooms.append({"name": f"{alias}{no}", "building_code": b["DM"],
                              "building": alias, "seats": seats, "kind": kind})
    return rooms


ROSTER = make_roster()


def free_periods(room: dict, date: str) -> set:
    """某教室某天哪些节次空闲（1..12）。"""
    rng = random.Random(f"{date}|{room['building']}|{room['name']}")
    weekday = dt.date.fromisoformat(date).isoweekday()
    weekend = weekday >= 6

    profile = rng.random()
    if profile < 0.10:            # 自习室：几乎全天可用
        return {p for p in range(1, 13) if rng.random() > 0.04}
    if profile < 0.22:            # 满课教室
        return set()

    base = {"morning": 0.30 if weekend else 0.62,
            "afternoon": 0.26 if weekend else 0.55,
            "evening": 0.10 if weekend else 0.30}
    size_bonus = 0.10 if room["seats"] >= 180 else (0.04 if room["seats"] >= 110 else -0.04)

    free = set()
    for block in range(6):
        p1, p2 = block * 2 + 1, block * 2 + 2
        band = "morning" if p1 <= 4 else ("afternoon" if p1 <= 8 else "evening")
        p_busy = min(0.95, max(0.02, base[band] + size_bonus + rng.uniform(-0.12, 0.12)))
        if rng.random() > p_busy:     # 整块空闲
            free.update((p1, p2))
        elif rng.random() < 0.18:     # 只占一节
            if rng.random() < 0.5:
                free.add(p2)
            else:
                free.add(p1)
    return free


def run_of(free: set, p: int) -> tuple:
    a = b = p
    while a - 1 in free:
        a -= 1
    while b + 1 in free:
        b += 1
    return a, b


def row_for(room: dict, date: str, free: set, s: int, e: int):
    a, b = run_of(free, s)
    a, b = max(a, s), min(b, e)
    return {
        "JASDM": f"R{abs(hash((room['building'], room['name']))) % 9000 + 1000}",
        "JASMC": room["name"],
        "JXLDM": room["building_code"],
        "JXLDM_DISPLAY": room["building"],
        "XXXQDM": "01",
        "XXXQDM_DISPLAY": "前卫南区",
        "JASLXDM": "01" if room["kind"] == "多媒体" else "02",
        "JASLXDM_DISPLAY": room["kind"],
        "SKZWS": room["seats"],
        "KSZWS": int(room["seats"] * 0.5),
        "KXRQ": date,
        "KXJC": f"{a}-{b}" if a != b else f"{a}",
        "KXSJ": f"{PERIODS[a - 1]['from']}-{PERIODS[b - 1]['to']}",
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "MockEMAP/1.0"

    def log_message(self, fmt, *args):  # 安静一点
        pass

    # ---- 输出 ----
    def _json(self, payload, status=200, cookies=()):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json;charset=UTF-8")
        for c in cookies:
            self.send_header("Set-Cookie", c)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _html(self, text, cookies=()):
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html;charset=UTF-8")
        for c in cookies:
            self.send_header("Set-Cookie", c)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    @staticmethod
    def _dict_payload(rows):
        return {"code": "0", "msg": "success",
                "datas": {"dict": {"rows": rows, "totalSize": len(rows)}}}

    # ---- 路由 ----
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path.endswith("index.do"):
            self._html("<!doctype html><title>kxjas</title><script>var _WEU='mock'</script>",
                       cookies=("_WEU=mock-session; Path=/; HttpOnly",))
            return
        if path.endswith("xq.do"):
            self._json(self._dict_payload(CAMPUS))
            return
        if path.endswith("jxl.do"):
            rows = [{"DM": b["DM"], "MC": b["MC"]} for b in BUILDINGS]
            self._json(self._dict_payload(rows))
            return
        self._json({"code": "404", "msg": "not found"}, status=404)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", "replace") if length else ""
        form = {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}

        if path.endswith("cxkxjs.do"):
            self._query(form)
            return
        if path.endswith("jxl.do"):
            rows = [{"DM": b["DM"], "MC": b["MC"]} for b in BUILDINGS]
            self._json(self._dict_payload(rows))
            return
        if path.endswith("xq.do"):
            self._json(self._dict_payload(CAMPUS))
            return
        self._json({"code": "404", "msg": "not found"}, status=404)

    def _query(self, form):
        date = form.get("KXRQ") or dt.date.today().isoformat()
        try:
            s = int(form.get("KSJC") or 1)
            e = int(form.get("JSJC") or s)
        except ValueError:
            s = e = 1
        s, e = max(1, min(12, s)), max(1, min(12, e))
        if e < s:
            s, e = e, s
        building = (form.get("JXLDM") or "").strip()
        campus = (form.get("XXXQDM") or "01").strip()

        try:
            cache = getattr(self.server, "_cache")
        except AttributeError:
            cache = self.server._cache = {}

        rows = []
        for room in ROSTER:
            if building and room["building_code"] != building:
                continue
            key = (date, room["name"])
            if key not in cache:
                cache[key] = free_periods(room, date)
            free = cache[key]
            if all(p in free for p in range(s, e + 1)):
                rows.append(row_for(room, date, free, s, e))

        # 分页
        try:
            size = int(form.get("pageSize") or 200)
            page = int(form.get("pageNumber") or 1)
        except ValueError:
            size, page = 200, 1
        sl = rows[(page - 1) * size: page * size]
        self._json({"code": "0", "msg": "success",
                    "datas": {"cxkxjs": {"rows": sl, "totalSize": len(rows),
                                         "campus": campus}}})


class MockServer:
    """上下文管理器：在后台线程跑一个模拟服务。"""

    def __init__(self, port: int = 0):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8899)
    args = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"模拟教务服务已启动：http://127.0.0.1:{args.port}")
    print("按 Ctrl+C 退出。")
    srv.serve_forever()
