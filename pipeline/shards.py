"""分片与分层索引：让首屏体积与数据量彻底解耦。

为什么这么切（实测数据，2861 条真实推文）：

  首版把摘要内联进 HTML  -> 单页 1.3 MB
  改成 list-index.json   -> 758 KB（gzip 302 KB），国内直连 GitHub Pages 要 13 秒

302 KB 里 87% 是摘要和话题，而首屏其实只显示 12 条。所以再切一层：

  1. index.html        纯骨架，7 KB，不含数据
  2. list-index.json   元数据（id/等级/板块/日期/字数/互动），gzip ~64 KB
                       够做筛选、排序、分页计数，不含任何正文
  3. ex/<n>.json       摘要分块，每块 200 条，gzip ~14 KB
                       首屏只拉第 0 块，翻页再拉后续块
  4. data/*.json       全文分片，点「展开全文」才拉
  5. search-text.json  检索正文，用户首次输入关键词才拉

首屏总量从 314 KB 降到约 78 KB，快 4 倍。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

CHUNK_TARGET_BYTES = 90_000  # 全文分片目标体积（压缩前）

# 检索文本预留长度：300 字覆盖绝大多数主张句，
# 降到 150 会漏掉关键词落在后半段的推文（实测命中数从 14 掉到 13）
SEARCH_TEXT_CHARS = 300
# 卡片摘要长度：默认显示 3 行，64 字够用，超出走「展开全文」
EXCERPT_CHARS = 64
# 摘要分块：每块多少条。200 条 ≈ 14 KB(gzip)，首屏只需 1 块
EX_CHUNK_SIZE = 200

# 元数据列顺序，前端按同一顺序取值
META_COLS = ["id", "grade", "sec", "date", "chars", "likes", "views"]


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def build_shards(records: list[dict], out_dir: Path, slug: str) -> dict:
    """按板块切全文分片，返回索引元数据。

    每个分片是 {id: 全文}，前端展开时按板块命中对应分片。
    """
    shard_dir = out_dir / "data"
    shard_dir.mkdir(parents=True, exist_ok=True)

    by_section: dict[str, list[dict]] = {}
    for r in records:
        by_section.setdefault(r["section"], []).append(r)

    index: dict[str, list[str]] = {}
    total_shards = 0
    for sec, rows in by_section.items():
        shards: list[dict] = []
        current: dict[str, str] = {}
        size = 0
        for r in rows:
            text = r["text"]
            entry_size = len(text.encode("utf-8")) + len(r["id"]) + 8
            if size + entry_size > CHUNK_TARGET_BYTES and current:
                shards.append(current)
                current, size = {}, 0
            current[r["id"]] = text
            size += entry_size
        if current:
            shards.append(current)

        names = []
        for n, shard in enumerate(shards):
            name = f"{sec.replace(':', '_')}_{n}.json"
            (shard_dir / name).write_text(_dumps(shard), encoding="utf-8")
            names.append(name)
            total_shards += 1
        index[sec] = names

    (out_dir / "shard-index.json").write_text(_dumps(index), encoding="utf-8")
    return {"shards": total_shards, "index": index}


def build_list_index(records: list[dict], sections: list[dict], out_dir: Path) -> dict:
    """首屏元数据 + 摘要分块。

    元数据列式存储，键只写一次；摘要单独切块，首屏只取第一块。
    """
    sec_order = [s["key"] for s in sections]
    sec_pos = {k: i for i, k in enumerate(sec_order)}

    rows = [
        [
            r["id"],
            r["grade"],
            sec_pos.get(r["section"], 0),
            r["created_at"][:10].replace("-", ""),  # 20250612，省 2 字节/条
            r["chars"],
            r["likes"],
            r.get("views", 0),
        ]
        for r in records
    ]
    payload = {
        "secs": sec_order,
        "labels": [s["label"] for s in sections],
        "cols": META_COLS,
        "chunkSize": EX_CHUNK_SIZE,
        "rows": rows,
    }
    blob = _dumps(payload)
    (out_dir / "list-index.json").write_text(blob, encoding="utf-8")

    # 摘要分块：与 rows 严格同序，前端按 (下标 / chunkSize) 取块
    ex_dir = out_dir / "ex"
    ex_dir.mkdir(exist_ok=True)
    ex_bytes = 0
    n_chunks = 0
    first_chunk = None
    for start in range(0, len(records), EX_CHUNK_SIZE):
        part = records[start : start + EX_CHUNK_SIZE]
        items = [
            [r["excerpt"][:EXCERPT_CHARS], r.get("topic") or ""]
            for r in part
        ]
        chunk = _dumps({"s": start, "items": items})
        (ex_dir / f"{start // EX_CHUNK_SIZE}.json").write_text(chunk, encoding="utf-8")
        ex_bytes += len(chunk.encode("utf-8"))
        if first_chunk is None:
            first_chunk = {"s": start, "items": items}
        n_chunks += 1

    # meta / first_chunk 回传给构建器，内联进 HTML 首屏。
    # 首屏原本要串行跑 index.html → style.css + app.js → list-index.json → ex/0.json
    # 四次往返；实测同一文件在这条链路上耗时在 1.1s–40s 之间抖动，
    # 少一次往返就少一次撞上慢连接的机会。合并后 gzip 总量不变（约 87 KB）。
    return {
        "records": len(rows),
        "bytes": len(blob.encode("utf-8")),
        "ex_chunks": n_chunks,
        "ex_bytes": ex_bytes,
        "meta": payload,
        "first_chunk": first_chunk or {"s": 0, "items": []},
    }


def build_search_text(records: list[dict], out_dir: Path) -> dict:
    """检索正文索引：只在用户真正输入关键词时才下载，不拖累首屏。"""
    blob_map = {
        r["id"]: (r["text"][:SEARCH_TEXT_CHARS] + " " + (r.get("topic") or "")).lower()
        for r in records
    }
    blob = _dumps(blob_map)
    (out_dir / "search-text.json").write_text(blob, encoding="utf-8")
    return {"records": len(blob_map), "bytes": len(blob.encode("utf-8"))}


def build_site_search_index(archives: list[dict], out_dir: Path) -> dict:
    """总站跨作者索引：所有作者合并成一份，放根目录供 search.html 直接拉。

    作者名冗余进每条记录，前端不用再回查，省一次请求。
    """
    light = []
    for arc in archives:
        slug = arc["author"]["slug"]
        name = arc["author"]["name"]
        sec_label = {s["key"]: s["label"] for s in arc["sections"]}
        for r in arc["records"]:
            light.append(
                {
                    "i": r["id"],
                    "a": slug,
                    "n": name,
                    "g": r["grade"],
                    "l": sec_label.get(r["section"], r["section"]),
                    "d": r["created_at"][:10].replace("-", ""),
                    "x": r["excerpt"][:100],
                    "m": [r["likes"], r.get("views", 0)],
                    "h": (r["text"][:SEARCH_TEXT_CHARS] + " " + (r.get("topic") or "")).lower(),
                }
            )
    blob = _dumps({"records": light})
    (out_dir / "search-index.json").write_text(blob, encoding="utf-8")
    return {"records": len(light), "bytes": len(blob.encode("utf-8")), "items": light}
