"""交易系统总结：把 content/systems.json 渲染成作者页上的一块结构化卡片。

为什么单独放一个 json 而不是写进人物志：
- 人物志是叙事，交易系统是清单。读者的使用场景不同——想快速了解「他到底怎么
  下单的」的人不该被 7000 字长文挡住。
- 七个字段（市场 / 优势来源 / 入场 / 仓位与杠杆 / 出场 / 资金管理 / 失效条件）
  是固定结构，能横向对比三位作者，叙事文做不到这一点。
- 每条都要能点到原推。写成结构化数据，溯源校验才可能自动化。

渲染只做拼装，不做判断：字段里写什么就是什么。所有内容的准确性由
tools/verify_systems.py 把关（id 必须存在、必须属于该作者、七段必须齐全）。
"""

from __future__ import annotations

import json

from .common import ROOT

SYSTEMS = ROOT / "content" / "systems.json"
BASE = "https://x.com"


def _esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def load_all() -> dict:
    if not SYSTEMS.exists():
        return {}
    return json.loads(SYSTEMS.read_text(encoding="utf-8"))


def _src_links(ids: list[str], handle: str, rec_date: dict[str, str]) -> str:
    """把 id 列表变成「日期↗」链接组。日期让读者点之前就知道是哪一条。"""
    parts = []
    for tid in ids:
        url = f"{BASE}/{handle.lstrip('@')}/status/{tid}"
        date = (rec_date.get(str(tid)) or "")[:10]
        label = date.replace("-", ".") if date else "原文"
        parts.append(
            f'<a href="{_esc(url)}" target="_blank" rel="noopener noreferrer" '
            f'class="sys-src">{label} ↗</a>'
        )
    return " ".join(parts)


def render(slug: str, handle: str, rec_date: dict[str, str] | None = None) -> str:
    """返回交易系统区块的 HTML。没有该作者的数据就返回空串（不产出空壳）。"""
    data = load_all().get(slug)
    if not data:
        return ""
    rec_date = rec_date or {}

    rows = []
    for item in data.get("items", []):
        srcs = _src_links(item.get("src", []), handle, rec_date)
        rows.append(
            f"""<div class="sys-row">
  <div class="sys-k">{_esc(item.get('k', ''))}</div>
  <div class="sys-v">{_esc(item.get('v', ''))}<div class="sys-s">源：{srcs}</div></div>
</div>"""
        )

    meta = "".join(
        f'<span class="sys-tag">{_esc(x)}</span>'
        for x in (data.get("style"), data.get("horizon"))
        if x
    )

    return f"""<section class="block" id="system"><div class="wrap">
  <h2>交易系统总结<span class="sub">他实际怎么下单的 · 每条可点原文</span></h2>
  <div class="sys-meta">{meta}</div>
  <p class="sys-lead">{_esc(data.get('summary', ''))}</p>
  <div class="sys-table">{''.join(rows)}</div>
  <p class="sys-note">本表是对该作者公开推文的归纳，不是他自己写的策略说明书。
  凡是与原文不符处，以原文为准——每行末尾的日期都能点开核对。</p>
</div></section>"""


def brief(slug: str, limit: int = 46) -> str:
    """首页卡片用的一句话摘要。"""
    data = load_all().get(slug) or {}
    summary = data.get("summary", "")
    if not summary:
        return ""
    # 按句号截断，避免在半句中间断开
    for sep in ("。", "；"):
        idx = summary.find(sep)
        if 0 < idx <= limit + 20:
            return summary[: idx + 1]
    return summary[:limit] + "…" if len(summary) > limit else summary
