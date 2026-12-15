"""把 sitemap 里的全部 URL 主动推给 IndexNow（Bing / Yandex / Seznam / Naver）。

为什么需要这一步：sitemap 只是「声明有这些页面」，发现是排期行为 ——
新站上线后被动等抓取，实测长时间零收录。IndexNow 是即时通道，POST 之后
几分钟内就会来抓。

Google 不支持 IndexNow，只能去 Search Console 手动提交 sitemap。
这一点必须分清楚，不要以为推了 IndexNow 就等于进了 Google。

用法：
    python tools/indexnow_push.py            # 推送全部 URL
    python tools/indexnow_push.py --dry-run  # 只打印，不发请求

依赖：config.json 里 site.indexnow_key，且该密钥文件已随站点上线
（IndexNow 会先 GET 那个文件校验，没上线会返回 403）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.common import BUILD, load_config  # noqa: E402
from pipeline.seo import indexnow_payload  # noqa: E402

ENDPOINT = "https://api.indexnow.org/indexnow"
# 本机访问境外服务要走代理；GitHub Actions 的 runner 在境外，直连即可。
# 所以代理从环境变量读、默认不启用 —— 写死成 127.0.0.1:7890 的话 CI 里必然
# 连接被拒，而这一步是 continue-on-error，会静默失败、没人发现。
PROXY = (os.environ.get("INDEXNOW_PROXY") or "").strip()


def _opener() -> urllib.request.OpenerDirector:
    """按需挂代理。不传代理时用默认 opener，走环境变量里的直连设置。"""
    if PROXY:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": PROXY, "https": PROXY})
        )
    return urllib.request.build_opener()


def sitemap_urls() -> list[str]:
    sm = (BUILD / "sitemap.xml").read_text(encoding="utf-8")
    return re.findall(r"<loc>(.*?)</loc>", sm)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只打印，不发请求")
    ap.add_argument("--limit", type=int, default=0, help="只推前 N 条（调试用）")
    args = ap.parse_args()

    cfg = load_config()
    key = (cfg["site"].get("indexnow_key") or "").strip()
    if not key:
        print("config.json 缺 site.indexnow_key，先补上再推")
        return 1

    urls = sitemap_urls()
    if args.limit:
        urls = urls[: args.limit]
    print(f"待推 {len(urls)} 条 URL → {ENDPOINT}")

    payload = indexnow_payload(cfg, urls)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    if args.dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:800])
        return 0

    req = urllib.request.Request(
        ENDPOINT,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with _opener().open(req, timeout=40) as r:
            code = r.getcode()
            txt = r.read().decode("utf-8", "replace")
        # IndexNow 的返回码含义：200 全收、202 收下但 key 待校验、400 格式错、
        # 403 key 校验失败（密钥文件没上线或内容不符）、429 推太频繁。
        notes = {
            200: "全部接收",
            202: "已接收，密钥待对方校验（密钥文件可能还没部署上线）",
            400: "请求格式错误",
            403: "密钥校验失败 —— 确认 keyLocation 那个 txt 已能公网访问且内容一致",
            422: "URL 不属于该 host，或与 key 不匹配",
            429: "推送过于频繁，稍后再试",
        }
        print(f"HTTP {code} · {notes.get(code, '未知状态')}")
        if txt.strip():
            print(txt[:300])
        return 0 if code in (200, 202) else 2
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code} · {e.reason}")
        print(e.read().decode("utf-8", "replace")[:300])
        return 2
    except Exception as e:  # noqa: BLE001
        print(f"请求失败: {e}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
