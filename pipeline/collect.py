"""采集层：把各来源的推文统一成同一份 canonical JSON。

来源优先级：
  1. local      —— 读取 inbox/<slug>.jsonl | .json | .csv（最稳，先跑通用这个）
  2. twitterapi —— twitterapi.io 的 user/last_tweets，需要环境变量里放 key
  3. rss        —— RSS/Atom 抓取（微博镜像、Substack、公众号中转等）

用法：
  python -m pipeline.collect --source local
  python -m pipeline.collect --source twitterapi --author demo-perps

关于代理（重要）：
  本机访问 X 相关域名必须走 127.0.0.1:7890。但**不能依赖环境变量** ——
  宿主工具层会把 https_proxy 改写成随机端口的死代理（实测见过 63774/
  62151/62583），走环境变量会 TLS 握手失败。所以这里显式构造 ProxyHandler，
  并且用 bypass_env 让 urllib 忽略环境变量里的代理设置。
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

# 走代理才能访问的主机。不加代理时这些域名会 TLS 被 reset 或超时。
PROXY_HOSTS = ("twitter.com", "x.com", "twitterapi.io")

DEFAULT_PROXY = "http://127.0.0.1:7890"


def read_sync_state(slug: str) -> dict:
    """增量同步状态：记录 user_id、上次同步时间、累计条数、最新一条 id。

    单独放一个文件而不是塞进 inbox，是因为 inbox 是「数据」，
    这个是「同步元信息」——回滚数据时不该连带把游标也弄乱。
    """
    path = DATA / slug / "sync-state.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def update_sync_state(slug: str, patch: dict) -> dict:
    state = read_sync_state(slug)
    state.update({k: v for k, v in patch.items() if v is not None})
    write_json(DATA / slug / "sync-state.json", state)
    return state


def _proxy_for(url: str, cfg: dict) -> str:
    """按目标域名决定是否走代理。返回空串表示直连。

    配置里可用：
      collect.proxy          —— 代理地址，空串表示不走代理
      collect.proxy_hosts    —— 需要走代理的域名列表（覆盖默认）

    环境变量 COLLECT_PROXY 优先级最高：CI 在海外的 runner 上没有本地代理，
    需要能用环境变量把这个配置整个关掉，而不必改 config.json。
    """
    env_proxy = os.environ.get("COLLECT_PROXY")
    conf = cfg["collect"].get("proxy", DEFAULT_PROXY) if env_proxy is None else env_proxy
    if conf is False or conf == "" or conf == "0":
        return ""
    hosts = cfg["collect"].get("proxy_hosts") or PROXY_HOSTS
    host = urllib.parse.urlparse(url).hostname or ""
    if any(host == h or host.endswith("." + h) for h in hosts):
        return str(conf)
    return ""


def _opener(url: str, cfg: dict):
    """按目标 URL 构造 opener。

    bypass_env=True 是关键：否则 urllib 会去读 HTTPS_PROXY，
    而那个值在本机会被改写成死代理，导致本可直连的请求反而失败。
    """
    proxy = _proxy_for(url, cfg)
    if proxy:
        handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
    else:
        handler = urllib.request.ProxyHandler({})
    return urllib.request.build_opener(handler)


def http_get(url: str, cfg: dict, headers: dict | None = None, timeout: int = 30) -> bytes:
    """带代理判断的 GET。所有外部请求都走这里，便于统一控制代理行为。"""
    req = urllib.request.Request(url, headers=headers or {"Accept": "application/json"})
    opener = _opener(url, cfg)
    with opener.open(req, timeout=timeout) as resp:
        return resp.read()


def http_post(url: str, cfg: dict, body: dict, headers: dict | None = None, timeout: int = 30) -> bytes:
    """带代理判断的 POST。目前没有调用方 —— twitterapi.io 的实时流接口
    （x_user_stream/add_user_to_monitor_tweet）是 POST，留着备用；
    真接流式监控时记得一个 key 只能有一个 WebSocket 连接。"""
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    hdrs = {"Accept": "application/json", "Content-Type": "application/json"}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=payload, headers=hdrs, method="POST")
    opener = _opener(url, cfg)
    with opener.open(req, timeout=timeout) as resp:
        return resp.read()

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


def load_local(slug: str, author: dict, cfg: dict, incremental: bool = False, quiet: bool = False) -> list[dict]:
    """读取本地 inbox 文件。incremental 参数为签名统一而存在，本地源用不到
    （读的就是已合并后的成品）。quiet=True 时不打印读取日志——
    main 里重建 raw.json 时会二次调用，不打日志免得看起来像读了两次数据。"""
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
        if not quiet:
            print(f"  ← 读取 {path.relative_to(INBOX.parent)}: {len(rows)} 条")
        break
    else:
        if not quiet:
            print(f"  ! 未找到 inbox/{slug}.jsonl|json|csv，跳过")
        return []

    out = []
    for row in rows:
        rec = normalize_record(row, slug, author, cfg)
        if rec:
            out.append(rec)
    return out


def load_twitterapi(slug: str, author: dict, cfg: dict, incremental: bool = True) -> list[dict]:
    """twitterapi.io 的 user/last_tweets。

    两个和文档对齐的关键点（原实现没对上）：
      1. 官方每页**最多 20 条**，不是 100。原来 max_pages=20 只能拿 400 条，
         而感谢作者有 3393 条，永远抓不全。现在按 20 条/页算，并把
         max_pages 的语义说清楚：它是「最多翻多少页」。
      2. 支持**提前停止**：翻到已经归档过的推文就停。这既省时间也省钱
         （按返回条数计费，$0.15/千条），日常增量通常翻 1-2 页就完事。

    文档建议用 userId 而不是 userName（更快更稳，改名也不影响），
    所以先用 userName 解析一次 id 并缓存，之后都用 id。
    """
    opts = cfg["collect"]["twitterapi_io"]
    key = os.environ.get(opts.get("api_key_env", "TWITTERAPI_IO_KEY"), "")
    if not key:
        print(f"  ! 缺少环境变量 {opts.get('api_key_env')}，回退到本地文件")
        return load_local(slug, author, cfg)

    base = opts.get("endpoint", "https://api.twitterapi.io/twitter/user/last_tweets")
    base = base.split("/twitter/user/")[0] if "/twitter/user/" in base else "https://api.twitterapi.io"
    headers = {"X-API-Key": key, "Accept": "application/json"}

    # 已归档的 id 集合：用于判断「抓到旧推了，可以停」
    known: set[str] = set()
    if incremental:
        known = {str(r.get("id") or "") for r in _read_existing(slug)}
        if known:
            print(f"  · 已归档 {len(known)} 条，增量模式：遇到旧推即停")

    handle = author["handle"].lstrip("@")

    # 缓存 userId，避免每次都用 userName 走搜索路径
    state = read_sync_state(slug)
    user_id = state.get("user_id") or ""

    if not user_id:
        try:
            raw = http_get(
                f"{base}/twitter/user/{urllib.parse.quote(handle)}",
                cfg,
                headers=headers,
            )
            info = json.loads(raw.decode("utf-8"))
            user_id = str((info.get("data") or {}).get("id") or "")
            if user_id:
                print(f"  · 解析 userId={user_id}")
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as exc:
            print(f"  ! 解析 userId 失败: {exc}（继续用 userName）")

    collected: list[dict] = []
    cursor = ""
    per_page = int(opts.get("per_page", 20))
    max_pages = int(opts.get("max_pages", 20))
    reached_known = False

    for page in range(max_pages):
        params = {"includeReplies": "true"}
        if user_id:
            params["userId"] = user_id
        else:
            params["userName"] = handle
        if cursor:
            params["cursor"] = cursor
        url = f"{base}/twitter/user/last_tweets?{urllib.parse.urlencode(params)}"

        try:
            payload = json.loads(http_get(url, cfg, headers=headers).decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as exc:
            print(f"  ! 请求失败（第 {page + 1} 页）: {exc}")
            break

        node = payload.get("data")
        if isinstance(node, dict):
            tweets = node.get("tweets") or []
        elif isinstance(node, list):
            tweets = node
        else:
            tweets = payload.get("tweets") or []

        page_new = 0
        for tw in tweets:
            rid = str(tw.get("id") or "")
            if rid and rid in known:
                reached_known = True
                continue
            rec = normalize_record(tw, slug, author, cfg)
            if rec:
                collected.append(rec)
                page_new += 1

        print(f"  ← 第 {page + 1} 页: {len(tweets)} 条，新增 {page_new}，累计 {len(collected)}")

        cursor = payload.get("next_cursor") or ""
        if not cursor or not payload.get("has_next_page"):
            break
        if reached_known:
            print("  · 已碰到归档边界，停止翻页")
            break
        time.sleep(0.5)

    total = _merge_to_inbox(slug, collected) if collected else len(known)
    update_sync_state(
        slug,
        {
            "user_id": user_id,
            "last_sync": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "total": total,
            "newest_id": collected[0]["id"] if collected else state.get("newest_id", ""),
        },
    )
    if not collected:
        print("  · 没有新推文")
    return collected



def _read_existing(slug: str) -> list[dict]:
    """读取已有 inbox 记录，用于增量合并。

    这里只认 .jsonl（增量写入的目标格式）。.json/.csv 是用户手工导入的
    一次性数据，合并时如果也读进来，会把它和 jsonl 里的重复条目混在一起，
    反而需要额外的去重逻辑，所以不参与增量合并。
    """
    path = INBOX / f"{slug}.jsonl"
    if not path.exists():
        return []
    rows: list[dict] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                # 单行损坏不该让整次同步失败——跳过并计数
                continue
    return rows


def _merge_to_inbox(slug: str, fresh: list[dict], stats: dict | None = None) -> int:
    """增量合并写入 inbox/<slug>.jsonl，返回合并后总条数。

    原来的实现是 "w" 模式直接覆盖，等于每次抓取都把历史全冲掉：
    第一次抓到 400 条，第二次也只留 400 条，历史永久丢失。
    现在改成「读旧 → 按 id 合并 → 原子替换」：

      - 已存在的 id：保留旧的 upstream 分类（那是分析层的结果，重抓会丢），
        但用新数据刷新互动量（点赞/转发会涨）
      - 新 id：追加
      - 输出按 created_at 倒序，便于人工检查

    写入用临时文件 + replace，避免中途失败留下半个文件。
    """
    existing = _read_existing(slug)
    by_id: dict[str, dict] = {}
    for row in existing:
        rid = str(row.get("id") or "")
        if rid:
            by_id[rid] = row

    added = 0
    refreshed = 0
    for rec in fresh:
        rid = str(rec.get("id") or "")
        if not rid:
            continue
        prev = by_id.get(rid)
        if prev is None:
            by_id[rid] = rec
            added += 1
        else:
            # 保留旧记录里的分类字段（upstream），其余用新值覆盖
            merged = dict(prev)
            for key, value in rec.items():
                if key == "upstream" and prev.get("upstream"):
                    continue
                if value not in (None, "", [], {}):
                    merged[key] = value
            by_id[rid] = merged
            refreshed += 1

    if not by_id:
        return 0

    rows = sorted(
        by_id.values(),
        key=lambda r: (str(r.get("date") or r.get("created_at") or ""), str(r.get("id") or "")),
        reverse=True,
    )

    target = INBOX / f"{slug}.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for rec in rows:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    tmp.replace(target)

    print(f"  ↳ 合并写入 {target.relative_to(INBOX.parent)}：新增 {added}，刷新 {refreshed}，合计 {len(rows)}")
    if stats is not None:
        stats.update({"added": added, "refreshed": refreshed, "total": len(rows)})
    return len(rows)



def load_xapi(slug: str, author: dict, cfg: dict, incremental: bool = True) -> list[dict]:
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
        url = f"{base}{path}?{urllib.parse.urlencode(params)}"
        raw = http_get(url, cfg, headers={"Authorization": f"Bearer {token}"})
        return json.loads(raw.decode("utf-8"))

    handle = author["handle"].lstrip("@")
    try:
        me = call(f"/users/by/username/{handle}", {"user.fields": "id"})
        user_id = (me.get("data") or {}).get("id")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as exc:
        print(f"  ! 解析 user id 失败: {exc}")
        return load_local(slug, author, cfg)

    if not user_id:
        print("  ! 未能解析到 user id，回退到本地文件")
        return load_local(slug, author, cfg)

    known: set[str] = set()
    if incremental:
        known = {str(r.get("id") or "") for r in _read_existing(slug)}
        if known:
            print(f"  · 已归档 {len(known)} 条，增量模式：遇到旧推即停")

    collected: list[dict] = []
    token_next = None
    reached_known = False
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
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as exc:
            print(f"  ! 请求失败（第 {page + 1} 页）: {exc}")
            break

        tweets = payload.get("data") or []
        page_new = 0
        for tw in tweets:
            rid = str(tw.get("id") or "")
            if rid and rid in known:
                reached_known = True
                continue
            rec = normalize_record(tw, slug, author, cfg)
            if rec:
                collected.append(rec)
                page_new += 1
        print(f"  ← 第 {page + 1} 页: {len(tweets)} 条，新增 {page_new}，累计 {len(collected)}")
        token_next = (payload.get("meta") or {}).get("next_token")
        if not token_next or reached_known:
            break
        time.sleep(0.3)

    total = _merge_to_inbox(slug, collected) if collected else len(known)
    update_sync_state(
        slug,
        {
            "user_id": str(user_id),
            "last_sync": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "total": total,
        },
    )
    if not collected:
        print("  · 没有新推文")
    return collected


def load_browser(slug: str, author: dict, cfg: dict, incremental: bool = True) -> list[dict]:
    """浏览器登录态采集。真实现放在 collect_browser.py —— 那里有 Node 和
    Chrome 的依赖，混进这个纯标准库模块会让 CI 也得装浏览器。

    延迟导入是为了让 CI 里 `import pipeline.collect` 不会因为缺 shutil.which
    之类的问题提前失败（其实不会，但保持 collect.py 零额外依赖更干净）。
    """
    from .collect_browser import collect_via_browser

    opts = cfg["collect"].get("browser", {})
    return collect_via_browser(
        slug,
        author,
        cfg,
        max_pages=int(opts.get("max_pages", 30)),
        cdp_port=str(opts.get("cdp_port", "") or ""),
    )


LOADERS = {
    "local": load_local,
    "twitterapi": load_twitterapi,
    "xapi": load_xapi,
    "browser": load_browser,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="采集并归一化推文")
    parser.add_argument("--source", default=None, help="local | twitterapi | xapi | browser")
    parser.add_argument("--author", default=None, help="只处理指定 slug")
    parser.add_argument(
        "--full",
        action="store_true",
        help="全量重抓（默认增量：碰到已归档的推文就停）",
    )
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

    incremental = not args.full
    print(f"[collect] 来源={source}，作者 {len(authors)} 位，模式={'增量' if incremental else '全量'}")

    grand_total = 0
    for author in authors:
        slug = safe_slug(author["slug"])
        print(f"· {author['name']} ({author['handle']})")
        fresh = loader(slug, author, cfg, incremental=incremental)

        # raw.json 必须是「合并后的全量」，不能只写本次新抓的条目。
        # 增量模式下 fresh 只有几条新推，直接写 raw.json 会把历史冲掉，
        # 分析层拿到的语料会突然从 3393 条缩到个位数。
        merged = load_local(slug, author, cfg, quiet=True)
        if not merged:
            merged = fresh
        merged.sort(key=lambda r: r["created_at"], reverse=True)
        write_json(DATA / slug / "raw.json", merged)
        grand_total += len(merged)
        # 措辞要中性：local 源是把归档原样读进来，API 无 key 时也会回退到这里，
        # 一律说「新增」会让人以为每次都抓到了新内容。
        print(f"  ✓ raw.json 现有 {len(merged)} 条（本次得到 {len(fresh)}，含最短字数过滤）")

    print(f"[collect] 完成，共 {grand_total} 条 → data/*/raw.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
