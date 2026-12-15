"""一条命令把 SEO 全部跑完：体检 → 构建 → 校验 →（可选）推送。

设计目标是「不需要懂 SEO 也能用」：
    python tools/seo_all.py

它会依次做：
    1. 体检（不依赖站点，纯看配置与产物）：title 长度、canonical、sitemap、
       robots、feed、结构化数据字段、IndexNow 密钥
    2. 构建（python run.py）
    3. 起一个临时本地服务，跑 tools/verify_seo.js 的 30 项浏览器/HTTP 校验
    4. 全部通过后提示下一步；加 --push 就直接推 IndexNow

不做的事（必须人工，脚本代替不了）：
    · Google Search Console 提交 sitemap —— 要 Google 账号授权
    · 外链建设 —— 没有人能替你「让别的站链到你」

之所以把这些串起来：SEO 出问题的方式几乎都是「静默」的。
缺 @context 页面看着正常、sitemap 列了 noindex 页也不报错、
pubDate 写成 ISO 只有部分聚合器会丢条 —— 不主动断言就永远发现不了。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
sys.path.insert(0, str(ROOT))

PASS, FAIL = 0, 0


def ok(msg: str) -> None:
    global PASS
    PASS += 1
    print(f"  ✓ {msg}")


def bad(msg: str) -> None:
    global FAIL
    FAIL += 1
    print(f"  ✗ {msg}")


def check(cond: bool, ok_msg: str, bad_msg: str) -> None:
    """单条断言。

    存在的理由：`cond and ok(...) or bad(...)` 看着简洁，但 ok() 返回 None
    （falsy），所以条件为真时 `True and None` → None → 落到 or 分支，
    **通过和失败会同时打印**。这个坑第一次写就踩了，22 条误报全来自它。
    """
    if cond:
        ok(ok_msg)
    else:
        bad(bad_msg)


# ------------------------------------------------------------------ 静态体检


def check_static() -> None:
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    site = cfg["site"]

    print("\n[1] 站点基础配置")
    base = site.get("base_url", "")
    base.endswith("/") and base.startswith("https://")
    if base.startswith("https://") and base.endswith("/"):
        ok(f"base_url 是绝对地址且以 / 结尾：{base}")
    else:
        bad(f"base_url 不合法：{base}（必须以 https:// 开头、以 / 结尾）")

    title = site.get("title_seo") or site.get("title", "")
    if 16 <= len(title) <= 40:
        ok(f"SEO 标题 {len(title)} 字，在搜索结果可显示范围内")
    elif len(title) < 16:
        bad(f"SEO 标题只有 {len(title)} 字，缺关键词（建议 16~40 字）")
    else:
        bad(f"SEO 标题 {len(title)} 字，超过 40 字会被截断")

    desc = site.get("description", "")
    check(
        40 <= len(desc) <= 160,
        f"站点描述 {len(desc)} 字",
        f"站点描述 {len(desc)} 字，建议 40~160 字（过短没信息量，过长被截）",
    )

    h1_sub = site.get("h1_sub", "")
    check(
        len(h1_sub) >= 10,
        "首页 h1 配了描述性副标题",
        "缺 h1_sub：首页 h1 只有站名，等于放弃最重要的主题信号",
    )

    key = (site.get("indexnow_key") or "").strip()
    if re.fullmatch(r"[0-9a-f]{32,128}", key):
        ok("IndexNow 密钥格式合法")
    else:
        bad("IndexNow 密钥缺失或格式不对（需 32~128 位十六进制）")

    print("\n[2] 产物完整性")
    must = ["index.html", "search.html", "robots.txt", "sitemap.xml", "feed.xml",
            "assets/og-cover.png", "llms.txt"]
    for f in must:
        check((BUILD / f).exists(), f"{f} 存在", f"{f} 缺失")
    if key:
        kp = BUILD / f"{key}.txt"
        if kp.exists() and kp.read_text(encoding="utf-8").strip() == key:
            ok("IndexNow 密钥文件内容正确")
        else:
            bad("IndexNow 密钥文件缺失或内容不符")

    print("\n[3] 标题与描述的全站健康度")
    htmls = sorted(BUILD.rglob("*.html"))
    short, dup_desc, dup_title = [], {}, {}
    for f in htmls:
        h = f.read_text(encoding="utf-8")
        m = re.search(r"<title>(.*?)</title>", h)
        t = m.group(1) if m else ""
        if 0 < len(t) < 16:
            short.append((f.relative_to(BUILD).as_posix(), len(t), t))
        if len(t) > 60:
            short.append((f.relative_to(BUILD).as_posix(), len(t), "过长: " + t[:40]))
        d = re.search(r'<meta name="description" content="(.*?)">', h)
        if d:
            dup_desc.setdefault(d.group(1), []).append(f.name)
        dup_title.setdefault(t, []).append(f.relative_to(BUILD).as_posix())

    check(
        len(short) == 0,
        f"{len(htmls)} 个页面 title 长度全部合格",
        f"{len(short)} 个页面 title 有问题："
        + "; ".join(f"{p}({n}字)" for p, n, _ in short[:3]),
    )
    rd = {k: v for k, v in dup_desc.items() if len(v) > 1}
    check(len(rd) == 0, "没有重复的 description",
          f"{len(rd)} 组重复 description（会被判薄内容）")


# ------------------------------------------------------------------ 动态校验


def run_build() -> bool:
    print("\n[4] 构建")
    r = subprocess.run([sys.executable, "run.py"], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        bad(f"构建失败：{(r.stderr or r.stdout)[-400:]}")
        return False
    for line in (r.stdout or "").splitlines():
        if line.startswith("[seo]") or line.startswith("[build]"):
            print("   " + line)
    ok("构建完成")
    return True


def run_verify() -> bool:
    """起一个临时静态服务，跑 verify_seo.js。"""
    print("\n[5] 浏览器级校验（verify_seo.js）")
    import http.server
    import socketserver
    import threading

    os.chdir(ROOT)

    class _Quiet(http.server.SimpleHTTPRequestHandler):
        """默认 handler 会把每个请求打到 stderr，四十多个页面的日志会把
        真正的校验结论淹掉。这里只吞掉日志，其余行为不变。"""

        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(BUILD), **kw)

        def log_message(self, *a):
            pass

    handler = _Quiet
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as httpd:
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        time.sleep(0.6)
        env = dict(os.environ, BASE=f"http://127.0.0.1:{port}")
        r = subprocess.run(["node", "tools/verify_seo.js"], cwd=ROOT, env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        out = (r.stdout or "") + (r.stderr or "")
        httpd.shutdown()

    for line in out.splitlines():
        if line.strip().startswith(("ok ", "FAIL ")) or "通过" in line:
            print("   " + line.strip())
    if r.returncode != 0:
        bad("verify_seo 有失败项")
        return False
    ok("verify_seo 全部通过")
    return True


def push_indexnow() -> None:
    print("\n[6] 推送 IndexNow")
    proxy = os.environ.get("INDEXNOW_PROXY", "")
    if not proxy:
        # 本机默认走 7890；CI 里不需要，那边会自己直连
        proxy = "http://127.0.0.1:7890"
    env = dict(os.environ, INDEXNOW_PROXY=proxy)
    r = subprocess.run([sys.executable, "tools/indexnow_push.py"], cwd=ROOT, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    for line in out.splitlines():
        print("   " + line)
    check(r.returncode == 0, "IndexNow 推送成功", "IndexNow 推送失败（站点可能尚未部署）")


def main() -> int:
    ap = argparse.ArgumentParser(description="一键跑完 SEO 全流程")
    ap.add_argument("--push", action="store_true", help="全部通过后推送 IndexNow")
    ap.add_argument("--skip-build", action="store_true", help="跳过构建，只校验现有产物")
    args = ap.parse_args()

    print("=" * 52)
    print("SEO 全流程体检")
    print("=" * 52)

    check_static()
    if not args.skip_build:
        if not run_build():
            print(f"\n通过 {PASS} / 失败 {FAIL}")
            return 1
        # 构建会改写产物，依赖产物的检查要重跑一遍
        check_static()
    run_verify()

    print("\n" + "=" * 52)
    print(f"通过 {PASS} / 失败 {FAIL}")
    if FAIL == 0:
        print("\nSEO 全部通过。仍需人工做的两件事：")
        print("  1. Google Search Console 提交 sitemap（要 Google 账号，脚本代替不了）")
        print("     https://search.google.com/search-console")
        print("  2. 外链：让别的网站链接到这里，这是唯一真正的排名加速器")
    print("=" * 52)

    if FAIL == 0 and args.push:
        push_indexnow()
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
