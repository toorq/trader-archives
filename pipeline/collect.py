"""采集层：把各来源的推文统一成同一份 canonical JSON。

来源优先级：
  1. local      —— 读取 inbox/<slug>.jsonl | .json | .csv（最稳，先跑通用这个）
  2. twitterapi —— twitterapi.io 的 user/last_tweets，需要环境变量里放 key
  3. rss        —— RSS/Atom 抓取（微博镜像、Substack、公众号中转等）

用法：
  python -m pipeline.collect --source local
  python -m pipeline.collect --source twitterapi --author demo-perps
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .common import DATA, INBOX, clean_text, load_config, safe_slug, write_json

CANONICAL_FIELDS = (
    "id",
    "slug",
    "created_at",
    "text",
    "url",
    "likes",
    "retweets",
    "replies",
    "quotes",
    "media",
    "lang",
    "is_retweet",
)


def _to_int(value, default: int = 0) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().lower().replace(",", "")
    mult = 1
    if text.endswith("k"):
        mult, text = 1000, text[:-1]
    elif text.endswith("m"):
        mult, text = 1_000_000, text[:-1]
    try:
        return int(float(text) * mult)
    except ValueError:
        return default


def _normalize_ts(value: str) -> str:
    """尽量产出 ISO8601 UTC；X 原生格式 'Wed Oct 10 20:19:24 +0000 2022' 也兼容。"""
    if not value:
        return ""
    raw = str(value).strip()
    if raw.isdigit():
        ts = int(raw)
        if ts > 10_000_000_000:
            ts //= 1000
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
        try:
            return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.strptime(raw[:26], fmt))
        except ValueError:
            continue
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.strptime(raw, "%a %b %d %H:%M:%S %z %Y"))
    except ValueError:
        pass
    return raw[:25]


def _first(record: dict, *keys, default=None):
    """按顺序取第一个非空字段。注意不能用 `a or b`，因为 0 是合法计数。"""
    for key in keys:
        value = record.get(key)
        if value is not None and value != "":
            return value
    return default


def normalize_record(record: dict, slug: str, author: dict, cfg: dict) -> dict | None:
    text = clean_text(
        _first(record, "text", "full_text", "content", default=""),
        strip_urls=cfg["collect"].get("strip_urls", False),
    )
    min_chars = cfg["collect"].get("min_chars", 24)
    if len(text) < min_chars:
        return None

    raw_id = str(_first(record, "id", "id_str", "tweet_id", "id_str", default=""))
    if not raw_id:
        import hashlib

        raw_id = "h" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]

    fallback_url = f"https://x.com/{author['handle'].lstrip('@')}/status/{raw_id}" if raw_id.isdigit() else ""

    # twitterapi.io 用 createdAt / likeCount 驼峰命名，X 官方 v2 用 created_at / public_metrics
    metrics = record.get("public_metrics") or {}
    rec = {
        "id": raw_id,
        "slug": slug,
        "created_at": _normalize_ts(_first(record, "createdAt", "created_at", "date", "time", default="")),
        "text": text,
        "url": _first(record, "tweetUrl", "url", "permalink", default="") or fallback_url,
        "likes": _to_int(
            _first(record, "likeCount", "likes", "like_count", "favorite_count", "favoriteCount",
                   default=metrics.get("like_count"))
        ),
        "retweets": _to_int(
            _first(record, "retweetCount", "retweets", "retweet_count",
                   default=metrics.get("retweet_count"))
        ),
        "replies": _to_int(
            _first(record, "replyCount", "replies", "reply_count",
                   default=metrics.get("reply_count"))
        ),
        "quotes": _to_int(
            _first(record, "quoteCount", "quotes", "quote_count",
                   default=metrics.get("quote_count"))
        ),
        "views": _to_int(_first(record, "viewCount", "views", "impression_count", default=0)),
        "media": record.get("local_images") or record.get("media") or record.get("extendedEntities") or [],
        "lang": record.get("lang") or "",
        "is_retweet": bool(
            _first(record, "isRetweet", "is_retweet", "retweeted", default=False)
            or text.startswith("RT @")
        ),
    }

    # 上游若已带分类体系（如开源数据集），原样透传，分析层会优先采用
    upstream = {
        "domainId": record.get("domainId"),
        "domainName": record.get("domainName"),
        "volumeName": record.get("volumeName"),
        "topicId": record.get("topicId"),
        "topicTitle": record.get("topicTitle"),
        "roleLabel": record.get("roleLabel"),
        "qualityTier": record.get("qualityTier"),
        "qualityScore": record.get("qualityScore"),
        "shortNote": record.get("shortNote"),
    }
    if any(v not in (None, "") for v in upstream.values()):
        rec["upstream"] = {k: v for k, v in upstream.items() if v not in (None, "")}

    return rec


def load_local(slug: str, author: dict, cfg: dict) -> list[dict]:
    candidates = [
        INBOX / f"{slug}.jsonl",
        INBOX / f"{slug}.json",
        INBOX / f"{slug}.csv",
    ]
    rows: list[dict] = []
    for path in candidates:
        if not path.exists():
            continue
        if path.suffix == ".jsonl":
            with path.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        rows.append(json.loads(line))
        elif path.suffix == ".json":
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                payload = payload.get("tweets") or payload.get("data") or payload.get("items") or []
            rows.extend(payload)
        elif path.suffix == ".csv":
            with path.open("r", encoding="utf-8-sig", newline="") as f:
                rows.extend(list(csv.DictReader(f)))
        print(f"  ← 读取 {path.relative_to(INBOX.parent)}: {len(rows)} 条")
        break
    else:
        print(f"  ! 未找到 inbox/{slug}.jsonl|json|csv，跳过")
        return []

    out = []
    for row in rows:
        rec = normalize_record(row, slug, author, cfg)
        if rec:
            out.append(rec)
    return out


def load_twitterapi(slug: str, author: dict, cfg: dict) -> list[dict]:
    opts = cfg["collect"]["twitterapi_io"]
    key = os.environ.get(opts.get("api_key_env", "TWITTERAPI_IO_KEY"), "")
    if not key:
        print(f"  ! 缺少环境变量 {opts.get('api_key_env')}，回退到本地文件")
        return load_local(slug, author, cfg)

    handle = author["handle"].lstrip("@")
    collected: list[dict] = []
    cursor = ""
    for page in range(opts.get("max_pages", 5)):
        query = urllib.parse.urlencode(
            {"userName": handle, "cursor": cursor, "includeReplies": "true"}
        )
        req = urllib.request.Request(
            f"{opts['endpoint']}?{query}",
            headers={"X-API-Key": key, "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
            print(f"  ! 请求失败（第 {page + 1} 页）: {exc}")
            break

        # 响应信封：{status, data:{tweets:[...]}, has_next_page, next_cursor}
        node = payload.get("data")
        if isinstance(node, dict):
            tweets = node.get("tweets") or []
        elif isinstance(node, list):
            tweets = node
        else:
            tweets = payload.get("tweets") or []

        for tw in tweets:
            rec = normalize_record(tw, slug, author, cfg)
            if rec:
                collected.append(rec)
        print(f"  ← 第 {page + 1} 页: {len(tweets)} 条，累计有效 {len(collected)}")

        cursor = payload.get("next_cursor") or ""
        if not cursor or not payload.get("has_next_page"):
            break
        time.sleep(0.5)

    # 落盘到 inbox，便于复用与 diff
    _cache_to_inbox(slug, collected)
    return collected


def _cache_to_inbox(slug: str, collected: list[dict]) -> None:
    if not collected:
        return
    target = INBOX / f"{slug}.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as f:
        for rec in collected:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"  ↳ 已缓存到 {target.relative_to(INBOX.parent)}")


def load_xapi(slug: str, author: dict, cfg: dict) -> list[dict]:
    """X 官方 API v2：按 user id 取时间线。

    注意官方 API 是「按返回的资源数计费」，一页最多 100 条，
    所以 max_results 尽量开大，能显著摊薄单条成本。
    """
    opts = cfg["collect"].get("x_api", {})
    token = os.environ.get(opts.get("bearer_env", "X_BEARER_TOKEN"), "")
    if not token:
        print(f"  ! 缺少环境变量 {opts.get('bearer_env')}，回退到本地文件")
        return load_local(slug, author, cfg)

    base = opts.get("base", "https://api.x.com/2")

    def call(path: str, params: dict) -> dict:
        req = urllib.request.Request(
            f"{base}{path}?{urllib.parse.urlencode(params)}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))

    handle = author["handle"].lstrip("@")
    try:
        me = call(f"/users/by/username/{handle}", {"user.fields": "id"})
        user_id = (me.get("data") or {}).get("id")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
        print(f"  ! 解析 user id 失败: {exc}")
        return load_local(slug, author, cfg)

    if not user_id:
        print("  ! 未能解析到 user id，回退到本地文件")
        return load_local(slug, author, cfg)

    collected: list[dict] = []
    token_next = None
    for page in range(opts.get("max_pages", 5)):
        params = {
            "max_results": str(opts.get("max_results", 100)),
            "tweet.fields": "created_at,public_metrics,lang,entities",
            "exclude": "retweets",
        }
        if token_next:
            params["pagination_token"] = token_next
        try:
            payload = call(f"/users/{user_id}/tweets", params)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
            print(f"  ! 请求失败（第 {page + 1} 页）: {exc}")
            break

        tweets = payload.get("data") or []
        for tw in tweets:
            rec = normalize_record(tw, slug, author, cfg)
            if rec:
                collected.append(rec)
        print(f"  ← 第 {page + 1} 页: {len(tweets)} 条，累计有效 {len(collected)}")
        token_next = (payload.get("meta") or {}).get("next_token")
        if not token_next:
            break
        time.sleep(0.3)

    _cache_to_inbox(slug, collected)
    return collected


LOADERS = {"local": load_local, "twitterapi": load_twitterapi, "xapi": load_xapi}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="采集并归一化推文")
    parser.add_argument("--source", default=None, help="local | twitterapi | xapi")
    parser.add_argument("--author", default=None, help="只处理指定 slug")
    args = parser.parse_args(argv)

    cfg = load_config()
    source = args.source or cfg["collect"].get("source", "local")
    loader = LOADERS.get(source)
    if loader is None:
        print(f"未知来源: {source}，可选 {list(LOADERS)}")
        return 1

    authors = cfg["authors"]
    if args.author:
        authors = [a for a in authors if a["slug"] == args.author]

    print(f"[collect] 来源={source}，作者 {len(authors)} 位")
    total = 0
    for author in authors:
        slug = safe_slug(author["slug"])
        print(f"· {author['name']} ({author['handle']})")
        records = loader(slug, author, cfg)
        records.sort(key=lambda r: r["created_at"], reverse=True)
        write_json(DATA / slug / "raw.json", records)
        total += len(records)
        print(f"  ✓ 有效 {len(records)} 条")

    print(f"[collect] 完成，共 {total} 条 → data/*/raw.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
