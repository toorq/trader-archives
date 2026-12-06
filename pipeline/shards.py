"""分片与分层索引：让页面体积与数据量解耦。

三层设计（参考站把全文内联进 HTML，单作者页 1.6 MB，这里刻意避开）：
  1. index.html        —— 纯骨架，几 KB，不含任何数据
  2. list-index.json   —— 首屏摘要，约 65 字节/条，2861 条 ≈ 200 KB(gzip)
  3. data/*.json       —— 全文分片，按板块切分，展开时只拉需要的那一片
  4. search-text.json  —— 检索正文，只在用户首次输入关键词时才下载

首屏不加载检索正文，是全站体积能压下来的关键。
"""

from __future__ import annotations

import json
from pathlib import Path

CHUNK_TARGET_BYTES = 90_000  # 单片目标体积（压缩前）

# 检索文本预留长度：够覆盖绝大多数关键词命中位置，又不至于让索引翻倍
SEARCH_TEXT_CHARS = 300
# 首屏摘要长度：卡片默认显示 3 行，64 字够用，超出走"展开全文"
EXCERPT_CHARS = 64


def slim_record(r: dict, sec_pos: int) -> dict:
    """首屏摘要索引，约 155 字节/条。

    可选字段为空时直接不写键：2861 条里 topic 大半为空，
    省下的 `"t":""` 就有 20 多 KB。
    """
    out = {
        "i": r["id"],
        "g": r["grade"],
        "s": sec_pos,
        "x": r["excerpt"][:EXCERPT_CHARS],
        "c": r["chars"],
        "d": r["created_at"][:10].replace("-", ""),  # 20240115，省 2 字节/条
        "m": [r["likes"], r.get("views", 0)],
    }
    if r.get("topic"):
        out["t"] = r["topic"]
    return out


def build_shards(records: list[dict], out_dir: Path, slug: str) -> dict:
    """按板块分片，返回索引元数据。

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
            (shard_dir / name).write_text(
                json.dumps(shard, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
            names.append(name)
            total_shards += 1
        index[sec] = names

    (out_dir / "shard-index.json").write_text(
        json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    return {"shards": total_shards, "index": index}


def build_list_index(records: list[dict], sections: list[dict], out_dir: Path) -> dict:
    """首屏摘要索引外置：HTML 不再内联上千条记录，页面体积与数据量解耦。

    板块用数字下标引用，labels 单独给一份有序数组，省掉每条重复的长字符串。
    """
    sec_order = [s["key"] for s in sections]
    sec_pos = {k: i for i, k in enumerate(sec_order)}

    light = [slim_record(r, sec_pos.get(r["section"], 0)) for r in records]
    payload = {
        "secs": sec_order,
        "labels": [s["label"] for s in sections],
        "records": light,
    }
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    (out_dir / "list-index.json").write_text(blob, encoding="utf-8")
    return {"records": len(light), "bytes": len(blob.encode("utf-8"))}


def build_search_text(records: list[dict], out_dir: Path) -> dict:
    """检索正文索引：只在用户真正输入关键词时才下载，不拖累首屏。"""
    blob_map = {}
    for r in records:
        blob_map[r["id"]] = (r["text"][:SEARCH_TEXT_CHARS] + " " + r.get("topic", "")).lower()
    blob = json.dumps(blob_map, ensure_ascii=False, separators=(",", ":"))
    (out_dir / "search-text.json").write_text(blob, encoding="utf-8")
    return {"records": len(blob_map), "bytes": len(blob.encode("utf-8"))}


def build_search_index(records: list[dict], sections: list[dict], out_dir: Path) -> dict:
    """单作者检索索引，留在作者目录下备用。"""
    sec_label = {s["key"]: s["label"] for s in sections}
    light = [
        {
            "i": r["id"],
            "a": r["slug"],
            "g": r["grade"],
            "l": sec_label.get(r["section"], r["section"]),
            "d": r["created_at"][:10].replace("-", ""),
            "x": r["excerpt"][:100],
            "t": r.get("topic", ""),
            "m": [r["likes"], r.get("views", 0)],
            "h": (r["text"][:SEARCH_TEXT_CHARS] + " " + r.get("topic", "")).lower(),
        }
        for r in records
    ]
    payload = {"records": light}
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    (out_dir / "search-index.json").write_text(blob, encoding="utf-8")
    return {"records": len(light), "bytes": len(blob.encode("utf-8"))}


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
                    "t": r.get("topic", ""),
                    "m": [r["likes"], r.get("views", 0)],
                    "h": (r["text"][:SEARCH_TEXT_CHARS] + " " + r.get("topic", "")).lower(),
                }
            )
    payload = {"records": light}
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    (out_dir / "search-index.json").write_text(blob, encoding="utf-8")
    return {"records": len(light), "bytes": len(blob.encode("utf-8"))}
