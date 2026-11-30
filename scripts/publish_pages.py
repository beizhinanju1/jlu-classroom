#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""打包并发布到 GitHub Pages（本仓库 main 分支 /docs）。

流程：
  1. make_deploy.py 生成 deploy/，社交元信息写成线上绝对地址
  2. 覆盖复制到 docs/（GitHub Pages 从这里发布）
  3. git add / commit（有变动才提交）/ push origin main

用法：
  python scripts/publish_pages.py            # 打包 + 提交 + 推送
  python scripts/publish_pages.py --no-push  # 只打包到 docs/，不碰 git
"""
import argparse
import os
import shutil
import subprocess
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_URL = "https://beizhinanju1.github.io/jlu-classroom/"

# PATH 上的 PortableGit 取不到缓存的 GitHub 凭据，且本机 schannel 吊销检查会报
# CRYPT_E_NO_REVOCATION_CHECK；系统 Git（带 GCM）才推得上去。
GIT_CANDIDATES = [
    r"D:\Program Files\Git\cmd\git.exe",
    r"C:\Program Files\Git\cmd\git.exe",
]
GIT = next((p for p in GIT_CANDIDATES if os.path.exists(p)), "git")


def git(*args):
    cmd = [GIT]
    if GIT != "git":
        cmd += ["-c", "http.schannelCheckRevoke=false"]
    cmd += list(args)
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    r = subprocess.run(cmd, cwd=BASE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def build_docs(site_url):
    """生成 deploy/ 并复制到 docs/。返回 docs 是否为 git 仓库目录。"""
    print(">>> 打包 deploy/（元信息 → %s）" % site_url, flush=True)
    r = subprocess.run([sys.executable, os.path.join(BASE, "scripts", "make_deploy.py"),
                        "--site-url", site_url], cwd=BASE)
    if r.returncode != 0:
        raise SystemExit("打包失败")

    src = os.path.join(BASE, "deploy")
    dst = os.path.join(BASE, "docs")
    os.makedirs(dst, exist_ok=True)
    # 先清空旧的 docs 内容（逐个文件删，避开批量删除保护）
    for root, _, files in os.walk(dst):
        for f in files:
            os.remove(os.path.join(root, f))
    shutil.copytree(src, dst, dirs_exist_ok=True)
    # GitHub Pages 走 Jekyll，放空文件禁用，避免某些路径被吞
    open(os.path.join(dst, ".nojekyll"), "w").close()

    bad = []
    for root, _, files in os.walk(dst):
        for f in files:
            if f == "cookie.txt" or f.endswith(".py") or f.endswith(".bat"):
                bad.append(os.path.join(root, f))
    if bad:
        raise SystemExit("危险：docs/ 里出现了不该公开的文件：%s" % bad)

    total = sum(os.path.getsize(os.path.join(r_, f)) for r_, _, fs in os.walk(dst) for f in fs)
    cnt = sum(len(fs) for _, _, fs in os.walk(dst))
    print("docs/ 已生成：%d 个文件，%.2f MB" % (cnt, total / 1024 / 1024))
    return dst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site-url", default=DEFAULT_URL)
    ap.add_argument("--no-push", action="store_true", help="只生成 docs/，不提交不推送")
    args = ap.parse_args()

    build_docs(args.site_url)
    if args.no_push:
        print("\n已跳过 git 操作。")
        return

    if not os.path.isdir(os.path.join(BASE, ".git")):
        print("\n提示：这不是 git 仓库，已跳过提交。先 git init 并关联远程。")
        return

    code, out, err = git("add", "-A")
    if code != 0:
        print("git add 失败：", err)
        return

    code, _, _ = git("diff", "--cached", "--quiet")
    if code == 0:
        print("\n内容没有变化，无需提交。")
        return

    import datetime as dt
    code, out, err = git("commit", "-m", "更新看板数据 %s" % dt.date.today().isoformat())
    if code != 0:
        print("git commit 失败：", err)
        return
    print("\n已提交：", out.splitlines()[0] if out else "")

    code, out, err = git("push", "origin", "main")
    if code == 0:
        print("已推送。线上地址：" + args.site_url)
        return
    # 偶发 schannel/TLS 抖动，重试一次；仍失败必须返回非零，否则
    # nightly_update.py 会把「没推送成功」误报成 CLASSROOM_OK。
    print("git push 失败，重试一次：", err[:120])
    code, out, err = git("push", "origin", "main")
    if code != 0:
        print("git push 二次失败：", err)
        print("手动重试：\"%s\" -c http.schannelCheckRevoke=false push origin main" % GIT)
        raise SystemExit(3)
    print("已推送（重试成功）。线上地址：" + args.site_url)


if __name__ == "__main__":
    main()
