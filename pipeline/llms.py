"""生成面向 AI Agent 的取数入口：llms.txt 与 DATASET_MANIFEST.json。

llms.txt 是一个约定俗成的纯文本索引（llmstxt.org），让模型在抓取站点时
不必解析 HTML 就能知道有哪些数据、字段是什么、怎么取。参考站也这么做。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

FIELDS = [
    ("id", "推文 ID，与原文链接中的数字一致"),
    ("created_at", "发布时间，ISO8601 UTC"),
    ("grade", "分级：S 精选 / A 优质 / B 一般 / C 边缘（流水账、日常、短回复）"),
    ("score", "综合评分 0-100，由互动分位、内容厚度、主题聚焦加权"),
    ("section", "所属板块 key，见下方板块表"),
    ("chars", "正文字数"),
    ("likes / retweets / replies / quotes", "互动量，采集时快照"),
    ("excerpt", "100 字摘要"),
    ("text", "完整正文"),
    ("url", "原推链接"),
]


def _words(n: int) -> str:
    """字数口径。不足一万给原数，避免「约 0.1 万字」这种零信息量读数。"""
    if n < 10_000:
        return f"{n} 字"
    return f"{n / 10000:.1f} 万字"


def _field_table(rows: list[tuple[str, str]]) -> str:
    lines = ["| 字段 | 说明 |", "| --- | --- |"]
    lines += [f"| `{k}` | {v} |" for k, v in rows]
    return "\n".join(lines)


def build_manifest(cfg: dict, arc: dict) -> dict:
    a, st = arc["author"], arc["stats"]
    slug = a["slug"]
    site = cfg["site"]
    base = site.get("base_url", "").rstrip("/")
    return {
        "dataset": f"{a['name']} 推文归档",
        "author": {"name": a["name"], "handle": a["handle"], "focus": a["focus"]},
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "license": "内容版权归原作者所有；本数据集仅作个人研究归档，转载需自行确认合规",
        "stats": {
            "tweets": st["total"],
            "S": st["s"],
            "A": st["a"],
            "B": st["b"],
            "chars": st["chars"],
            "mental_models": st["models"],
            "date_range": [st["first_date"][:10], st["last_date"][:10]],
        },
        "sections": [
            {"key": s["key"], "label": s["label"], "desc": s["desc"], "count": s["count"]}
            for s in arc["sections"]
        ],
        "files": [
            {
                "path": f"{base}/{slug}/{slug}_tweets.csv",
                "format": "csv",
                "encoding": "utf-8-sig",
                "note": "全量归档，Excel 双击不乱码",
            },
            {
                "path": f"{base}/{slug}/{slug}_featured.csv",
                "format": "csv",
                "encoding": "utf-8-sig",
                "note": "仅 S / A 级精选",
            },
            {
                "path": f"{base}/{slug}/{slug}_mental_models.csv",
                "format": "csv",
                "encoding": "utf-8-sig",
                "note": "抽取出的核心观点句，附溯源推文 ID",
            },
            {
                "path": f"{base}/{slug}/list-index.json",
                "format": "json",
                "note": "首屏摘要索引，每条约 160 字节，字段 i/d/g/s/x/c/m/t",
            },
            {
                "path": f"{base}/{slug}/search-text.json",
                "format": "json",
                "note": "检索用正文，{推文ID: 正文前300字}",
            },
            {
                "path": f"{base}/{slug}/shard-index.json",
                "format": "json",
                "note": "全文分片索引，{板块key: [分片文件名]}",
            },
            {
                "path": f"{base}/{slug}/profile.html",
                "format": "html",
                "note": "人物志：故事 / 性格 / 经历 / 交易策略的长文归纳，含引文溯源",
                "optional": True,
            },
            {
                "path": f"{base}/{slug}/system.html",
                "format": "html",
                "note": "交易系统拆解：市场 / 优势 / 入场 / 仓位 / 出场 / 资金 / 失效条件，每条可溯源",
                "optional": True,
            },
        ],
        "fields": {k: v for k, v in FIELDS},
    }


def render_llms(cfg: dict, arc: dict, manifest: dict) -> str:
    a, st = arc["author"], arc["stats"]
    slug = a["slug"]
    site = cfg["site"]
    base = site.get("base_url", "").rstrip("/")
    site_url = f"{base}/{slug}/" if base else f"{slug}/"

    # 只有写过人物志的作者才列这一节，否则给出一个 404 链接
    from .profile import has_profile, has_system  # 延迟导入：避免 llms ← profile ← common 的循环

    profile_block = (
        f"""## 人物志

本站为该作者整理了一篇长文画像（故事 / 性格 / 经历 / 交易策略），
所有引文均标注日期，可按日期在此归档中回溯原文：

    {site_url}profile.html

"""
        if has_profile(slug)
        else ""
    )

    system_block = (
        f"""## 交易系统拆解

另有一篇只讲「他实际怎么下单」的长文，以 市场 / 优势来源 / 入场 /
仓位与杠杆 / 出场 / 资金管理 / 失效条件 七段为骨架展开，另附矛盾与
不可自证之处、可执行清单。每条引文都标注原推日期与点赞数：

    {site_url}system.html

"""
        if has_system(slug)
        else ""
    )

    section_lines = "\n".join(
        f"| `{s['key']}` | {s['label']} | {s['count']} | {s['desc']} |"
        for s in arc["sections"]
    )

    # 溯源要给出可直接打开的 URL。只写 19 位推文 id 的话，人和模型都
    # 没法核对——id 不是地址。url 从 records 里取，避免硬拼 handle。
    rec_url = {r["id"]: r.get("url", "") for r in arc["records"]}
    model_lines = "\n".join(
        f"- [{m['ref']}] {m['text']} → {rec_url.get(str(m['tweet_id']), '#' + str(m['tweet_id']))}"
        for m in arc["models"][:12]
    ) or "- 暂无"

    return f"""# {a['name']} {a['handle']} 推文归档

> {a['focus']}

这是对 {a['name']}（{a['handle']}）公开推文的整理归档，已去重、按主题分区、分级并抽取核心观点。
共 {st['total']} 条推文（S 级 {st['s']} 条 / A 级 {st['a']} 条），总计约 {_words(st['chars'])}，
时间跨度 {st['first_date'][:10]} 至 {st['last_date'][:10]}。

在线站点：{site_url}

{profile_block}{system_block}## 数据获取

如需机器读取，直接取以下文件，不需要解析页面：

- `{slug}_tweets.csv` —— 全量归档（UTF-8-SIG，Excel 直开）
- `{slug}_featured.csv` —— 仅 S / A 级精选，适合精读
- `{slug}_mental_models.csv` —— 核心观点句 + 溯源 ID
- `list-index.json` —— 首屏摘要索引，每条约 160 字节，适合快速扫一遍全量
- `search-text.json` —— 检索用正文（每条前 300 字），需要跑关键词匹配时用
- `data/` + `shard-index.json` —— 全文分片，按板块切成 ≤90 KB 的小文件，按需取

## 字段说明

{_field_table(FIELDS)}

## 板块分布

| key | 板块 | 条数 | 说明 |
| --- | --- | --- | --- |
{section_lines}

## 核心观点

{model_lines}

## 使用约束

- 分级（S/A/B）是启发式规则产物，用于排序辅助，不代表内容价值判断
- 互动量是采集时快照，非实时数据
- 内容版权归 {a['name']} 所有；引用请标注原始出处与原推链接
- 本归档未经作者本人审阅，可能存在遗漏或分类偏差
"""


def render_root_llms(cfg: dict, archives: list[dict], manifests: dict[str, dict]) -> str:
    site = cfg["site"]
    base = site.get("base_url", "").rstrip("/")
    total = sum(a["stats"]["total"] for a in archives)
    chars = sum(a["stats"]["chars"] for a in archives)

    rows = []
    for arc in archives:
        a, st = arc["author"], arc["stats"]
        rows.append(
            f"| {a['name']} | {a['handle']} | {st['total']} | {st['s']} | "
            f"{a['focus']} | `{a['slug']}/{a['slug']}_tweets.csv` |"
        )

    return f"""# {site['title']}

> {site['description']}

本站在整理多位实战交易员的公开推文，统一去重、语义分区、分级并抽取核心观点。
当前收录 {len(archives)} 位作者，共 {total} 条推文，约 {_words(chars)}。

在线站点：{base}/

## 收录作者

| 作者 | 账号 | 条数 | S 级 | 方向 | 全量数据 |
| --- | --- | --- | --- | --- | --- |
{chr(10).join(rows)}

## 如何使用这份数据

每一位作者是一个独立目录，结构一致，可按下述方式取用：

1. 先读 `<slug>/llms.txt` 了解该作者的板块划分与核心观点
2. 需要精读就读 `<slug>/<slug>_featured.csv`（S/A 级精选）
3. 需要全量分析就读 `<slug>/<slug>_tweets.csv`
4. 只需程序化处理就取 `<slug>/list-index.json`（摘要）或 `<slug>/data/*.json`（全文分片）

## 跨作者检索

本站不提供 API。若要在本地做跨作者检索，把各目录下的
`<slug>_tweets.csv` 合并成一张表即可，公共字段完全一致。

## 使用约束

- 分级是启发式规则产物，仅作排序辅助
- 所有内容版权归各原作者，引用请保留原推链接
- 抓取与再分发他人内容涉及平台条款，请自行确认合规边界
"""


def write_all(cfg: dict, archives: list[dict], out_dir) -> dict[str, dict]:
    """写入每个作者目录的 llms.txt / DATASET_MANIFEST.json，以及总站版本。"""
    manifests: dict[str, dict] = {}
    for arc in archives:
        slug = arc["author"]["slug"]
        manifest = build_manifest(cfg, arc)
        manifests[slug] = manifest
        target = out_dir / slug
        target.mkdir(parents=True, exist_ok=True)
        (target / "llms.txt").write_text(render_llms(cfg, arc, manifest), encoding="utf-8")
        (target / "DATASET_MANIFEST.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    (out_dir / "llms.txt").write_text(
        render_root_llms(cfg, archives, manifests), encoding="utf-8"
    )
    (out_dir / "DATASET_MANIFEST.json").write_text(
        json.dumps(
            {
                "site": cfg["site"]["title"],
                "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "authors": [
                    {"slug": s, "name": m["author"]["name"], "stats": m["stats"]}
                    for s, m in manifests.items()
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return manifests
