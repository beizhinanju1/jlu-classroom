# -*- coding: utf-8 -*-
"""金智 EMAP 教务系统（iedu.jlu.edu.cn）最小客户端。

只做「空闲教室查询」需要的事：
  1. 进入 kxjas 应用，换取会话 _WEU
  2. 从应用元数据里取出字典地址，读校区 / 教学楼字典
  3. 按 校区 + 日期 + 节次 查空教室

只依赖 Python 标准库，不需要 pip 安装任何东西。

接口事实（2026-10-22 用真实会话核对过）：
  GET  /jwapp/sys/kxjas/*default/index.do           进入应用，下发 _WEU；未登录返回 401
  GET  /jwapp/sys/kxjas/modules/kxjscx.do?*json=1   应用元数据：models / controls / 字典 url
  POST /jwapp/sys/kxjas/modules/kxjscx/cxkxjs.do    查询动作
       表单：XXXQDM 校区 / KXRQ 日期 / KSJC 开始节次 / JSJC 结束节次 / XNXQDM 学年学期
       返回：{"code":0,"datas":{"cxkxjs":{"rows":[...],"totalSize":N}}}
       实测：不传 JXLDM 会返回全校区、每页参数被忽略（一次给全量），
       KXJC 形如 "10-10节"，KXSJ 是学校自己的时间串。
  字典：元数据 controls[].url 里给的是 /jwapp/code/<uuid>.do，必须加 ?*json=1
"""

from __future__ import annotations

import http.cookiejar
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

HOST = "https://iedu.jlu.edu.cn"
APP_NAME = "kxjas"
APP_ROOT = f"/jwapp/sys/{APP_NAME}/"
INDEX_PATH = f"{APP_ROOT}*default/index.do"
META_PATH = f"{APP_ROOT}modules/kxjscx.do?*json=1"
QUERY_PATH = f"{APP_ROOT}modules/kxjscx/cxkxjs.do"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36 Edg/141.0.0.0"
)

# 吉林大学本科教学作息时间表（2023-2024 学年第二学期起执行，本科生院公布）
PERIODS = [
    {"n": 1, "from": "08:00", "to": "08:45", "band": "上午"},
    {"n": 2, "from": "08:55", "to": "09:40", "band": "上午"},
    {"n": 3, "from": "10:00", "to": "10:45", "band": "上午"},
    {"n": 4, "from": "10:55", "to": "11:40", "band": "上午"},
    {"n": 5, "from": "13:30", "to": "14:15", "band": "下午"},
    {"n": 6, "from": "14:25", "to": "15:10", "band": "下午"},
    {"n": 7, "from": "15:30", "to": "16:15", "band": "下午"},
    {"n": 8, "from": "16:25", "to": "17:10", "band": "下午"},
    {"n": 9, "from": "18:20", "to": "19:05", "band": "晚上"},
    {"n": 10, "from": "19:05", "to": "19:50", "band": "晚上"},
    {"n": 11, "from": "20:00", "to": "20:45", "band": "晚上"},
    {"n": 12, "from": "20:45", "to": "21:30", "band": "晚上"},
]


class NotLoggedIn(RuntimeError):
    """会话失效 / 未登录。"""


class EmapError(RuntimeError):
    """接口返回了非预期内容。"""


def _cookie_objects(cookie_header: str, domain: str):
    """把浏览器里复制的 cookie 变成 cookiejar 能吃的 Cookie 对象。

    容错：允许带 "Cookie:" 前缀、带引号、多行粘贴、末尾多余分号。
    """
    raw = (cookie_header or "").strip().strip('"').strip("'")
    raw = re.sub(r"^\s*cookie\s*:\s*", "", raw, flags=re.I)
    raw = re.sub(r"[\r\n]+", "; ", raw)

    out = []
    for chunk in re.split(r";\s*", raw):
        if not chunk or "=" not in chunk:
            continue
        name, _, value = chunk.partition("=")
        name, value = name.strip(), value.strip()
        if not name or name.lower() in ("path", "domain", "expires", "max-age",
                                        "samesite", "secure", "httponly"):
            continue
        out.append(
            http.cookiejar.Cookie(
                version=0, name=name, value=value, port=None, port_specified=False,
                domain=domain, domain_specified=True, domain_initial_dot=False,
                path="/", path_specified=True, secure=True, expires=None,
                discard=False, comment=None, comment_url=None, rest={}, rfc2109=False,
            )
        )
    return out


class Session:
    def __init__(self, cookie: str = "", base: str = HOST, timeout: int = 25):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self._models = None
        self.jar = http.cookiejar.CookieJar()
        host = urllib.parse.urlparse(self.base).hostname or "iedu.jlu.edu.cn"
        for c in _cookie_objects(cookie, host):
            self.jar.set_cookie(c)
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )

    # ---------- 底层 ----------
    def _url(self, path: str) -> str:
        return path if path.startswith("http") else self.base + path

    def request(self, path: str, form: dict | None = None, referer: str | None = None):
        url = self._url(path)
        headers = {
            "User-Agent": UA,
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": referer or self._url(INDEX_PATH),
            "Accept-Encoding": "identity",
        }
        data = None
        if form is not None:
            data = urllib.parse.urlencode(form, encoding="utf-8").encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                raw = resp.read()
                final = resp.geturl()
                status = resp.status
        except urllib.error.HTTPError as e:  # 401/403/500 都当异常处理，但把内容带出来
            raw = e.read() if hasattr(e, "read") else b""
            final, status = e.geturl() if hasattr(e, "geturl") else url, e.code
        except urllib.error.URLError as e:
            raise EmapError(f"网络不通：{e.reason}") from e

        text = raw.decode("utf-8", "replace")
        if "cas.jlu.edu.cn" in final or "统一身份认证" in text[:4000] or 'name="fm1"' in text[:4000]:
            raise NotLoggedIn("会话已失效，需要重新登录教务系统后复制新的 Cookie。")
        if status == 401:
            raise NotLoggedIn(f"服务器返回 401：未登录或会话已过期。")
        if status == 403:
            raise EmapError(f"403 无权限：{url}（多半是路径不对，或该功能未对本账号开放）")
        if status >= 400:
            raise EmapError(f"HTTP {status}：{url}")
        return text

    def get_json(self, path: str, referer: str | None = None):
        return self._parse(self.request(path, None, referer), path)

    def post_json(self, path: str, form: dict, referer: str | None = None):
        return self._parse(self.request(path, form, referer), path)

    @staticmethod
    def _parse(text: str, path: str):
        t = text.strip()
        if not t:
            raise EmapError(f"空响应：{path}")
        if t[0] not in "{[":
            i, j = t.find("{"), t.rfind("}")
            if i >= 0 and j > i:
                t = t[i:j + 1]
        try:
            return json.loads(t)
        except json.JSONDecodeError as e:
            raise EmapError(f"返回不是 JSON：{path}（前 120 字符：{text[:120]!r}）") from e

    # ---------- 应用 ----------
    def enter_app(self):
        """进入 kxjas 应用，让服务端下发 _WEU。必须最先调用。"""
        html = self.request(INDEX_PATH)
        if "_WEU" not in html and not any(c.name == "_WEU" for c in self.jar):
            # 有些部署把 _WEU 放在 Set-Cookie 里而不是页面里，这里只做提示
            pass
        return html

    def fetch_dict(self, field: str):
        """读代码表。field 用元数据里的字段名：XXXQDM / JXLDM / JASLXDM。

        吉大的字典地址是 /jwapp/code/<uuid>.do，由应用元数据下发，不能靠猜。
        """
        urls = self.dict_urls()
        url = urls.get(field)
        if not url:
            raise EmapError(
                f"元数据里没有 {field} 的字典地址（现有：{', '.join(urls) or '无'}）")
        rows = fetch_dict_url(self, url)
        if not rows:
            raise EmapError(f"{field} 字典返回空（{url}）")
        return rows

    # ---------- 元数据 ----------
    def models(self):
        if self._models is None:
            obj = self.get_json(META_PATH)
            models = obj.get("models") if isinstance(obj, dict) else None
            if not isinstance(models, list) or not models:
                raise EmapError("应用元数据里没有 models，接口可能变了")
            self._models = models
        return self._models

    def dict_urls(self) -> dict:
        """字段名 -> 字典地址，来自应用元数据中的 controls[].url。"""
        out = {}
        for m in self.models():
            if "kxjscx/cxkxjs.do" not in str(m.get("url") or ""):
                continue
            for c in m.get("controls") or []:
                url, name = c.get("url"), c.get("name")
                if name and isinstance(url, str) and url.endswith(".do"):
                    out[name] = url
        return out

    def query_rows(self, form: dict, page_size: int = 200, max_pages: int = 30):
        """查询空教室。实测吉大忽略分页参数、一次返回全量，这里仍按 totalSize 兜底翻页。"""
        rows, page, seen = [], 1, set()
        while page <= max_pages:
            obj = self.post_json(QUERY_PATH, {**form, "pageSize": str(page_size),
                                              "pageNumber": str(page)})
            page_rows = extract_rows(obj) or []
            fresh = 0
            for r in page_rows:
                if not isinstance(r, dict):
                    continue
                key = (r.get("JASMC"), r.get("JXLDM"))
                if key in seen:
                    continue
                seen.add(key)
                rows.append(r)
                fresh += 1
            total = extract_total(obj)
            if len(page_rows) < page_size or fresh == 0:
                break
            if total is not None and len(rows) >= total:
                break
            page += 1
            time.sleep(0.05)
        return rows


# ---------- 返回体解析 ----------
def fetch_dict_url(session: "Session", url: str):
    """按元数据给的地址读代码表，返回 [{code, name}]。"""
    sep = "&" if "?" in url else "?"
    obj = session.get_json(url + sep + "*json=1")
    rows = extract_rows(obj) or []
    return normalize_dict(rows)


def extract_rows(obj):
    if isinstance(obj, list):
        return obj
    if not isinstance(obj, dict):
        return None
    datas = obj.get("datas")
    if isinstance(datas, dict):
        for v in datas.values():
            if isinstance(v, dict):
                for key in ("rows", "list", "data"):
                    if isinstance(v.get(key), list):
                        return v[key]
            elif isinstance(v, list):
                return v
    for key in ("rows", "data", "list"):
        if isinstance(obj.get(key), list):
            return obj[key]
    return None


def extract_total(obj):
    if not isinstance(obj, dict):
        return None
    datas = obj.get("datas")
    if isinstance(datas, dict):
        for v in datas.values():
            if isinstance(v, dict):
                for key in ("totalSize", "total", "totalCount"):
                    try:
                        return int(v[key])
                    except (KeyError, TypeError, ValueError):
                        pass
    return None


def emap_message(obj) -> str:
    if isinstance(obj, dict):
        return f"code={obj.get('code')} msg={str(obj.get('msg'))[:80]}"
    return "非 JSON 对象"


def _pick(row: dict, *keys, default=""):
    for k in keys:
        v = row.get(k)
        if v not in (None, ""):
            return v
    return default


def normalize_dict(rows):
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        code = _pick(r, "DM", "CODE", "code", "id", "ID", "XXXQDM", "JXLDM", "value")
        name = _pick(r, "MC", "NAME", "name", "text", "XXXQMC", "JXLMC", "label")
        if code == "" or name == "":
            continue
        out.append({"code": str(code).strip(), "name": str(name).strip()})
    return out


# ---------- 业务解析 ----------
def room_from_row(row: dict) -> dict | None:
    name = _pick(row, "JASMC", "JSMC", "MC", "JASDM")
    if not name:
        return None

    def num(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return 0

    return {
        "name": str(name).strip(),
        "code": str(_pick(row, "JASDM", "JSID", "JASID")).strip(),
        "building_code": str(_pick(row, "JXLDM", "JZWDM", "LH")).strip(),
        "building": str(_pick(row, "JXLDM_DISPLAY", "JXLMC", "JZWMC")).strip(),
        "campus": str(_pick(row, "XXXQDM_DISPLAY", "XXXQMC", "XQMC")).strip(),
        "kind": str(_pick(row, "JASLXDM_DISPLAY", "JASLXMC", "JSLXMC")).strip(),
        "seats": num(_pick(row, "SKZWS", "ZWS", "RNRS")),
        "exam_seats": num(_pick(row, "KSZWS", "KSRS")),
        "free_range": str(_pick(row, "KXJC", "KXJC_DISPLAY", "JC")),
        "free_time": str(_pick(row, "KXSJ", "SJ")),
    }


def parse_range(text: str, limit: int = 12):
    """'3-4' / '3' / '3,4,5' → [3,4]（只保留 1..limit）"""
    out = set()
    for part in re.split(r"[,，\s]+", (text or "").strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,2})(?:-(\d{1,2}))?", part)
        if not m:
            continue
        a = int(m.group(1))
        b = int(m.group(2) or a)
        for i in range(a, b + 1):
            if 1 <= i <= limit:
                out.add(i)
    return sorted(out)
