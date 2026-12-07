"""作者人物志页面：把 content/profiles/<slug>.md 渲染成 build/<slug>/profile.html。

文章用 Markdown 存放而不是直接写 HTML，理由是这些内容以后大概率要改文字——
改数字、补一段、删掉不准确的说法。Markdown 改起来不需要碰模板，且能在
GitHub 上直接预览 diff。

构建器对缺失的文章是宽容的：没有 md 就不产出 profile.html，作者页上的入口
也不显示。这样新增作者时可以先上数据，文章慢慢补。
"""

from __future__ import annotations

import re
from pathlib import Path
from . import md
from .common import ROOT

PROFILE_DIR = ROOT / "content" / "profiles"

# 中文字符按 400 字/分钟，英文按 200 词/分钟粗算；混合文本直接按字符数走
_READ_CHARS_PER_MIN = 380


def profile_path(slug: str) -> Path:
    return PROFILE_DIR / f"{slug}.md"


def has_profile(slug: str) -> bool:
    return profile_path(slug).exists()


def _plain_len(text: str) -> int:
    """去掉 Markdown 标记后的正文字符数，用于估阅读时长。"""
    body = re.sub(r"[#>*`\-|\[\]()]", "", text)
    return len(re.sub(r"\s+", "", body))


def load_profile(slug: str) -> dict | None:
    path = profile_path(slug)
    if not path.exists():
        return None
    raw = path.read_text(encoding="utf-8")
    title, body_md = md.parse_lead(raw)
    chars = _plain_len(body_md)
    return {
        "title": title or "人物志",
        "html": md.to_html(body_md),
        "chars": chars,
        "minutes": max(1, round(chars / _READ_CHARS_PER_MIN)),
    }


def _fmt_words(n: int) -> str:
    """字数展示。不足一万直接给原数——「约 1k 字」这种四舍五入会把
    7000 字说成 8k，读者对篇幅的预期会差一截。"""
    if n < 10_000:
        return f"{n:,} 字"
    return f"{n / 10000:.1f} 万字"


def render_profile_body(arc: dict, prof: dict) -> str:
    """文章正文区。头部给作者身份 + 文章标题，不重复作者页已有的统计条。"""
    a, st = arc["author"], arc["stats"]

    # 目录：从 <h2> 里抽，数量少于 3 个就不生成——两个标题的目录没有意义
    heads = re.findall(r"<h2>(.*?)</h2>", prof["html"])
    toc = ""
    if len(heads) >= 3:
        items = "".join(f"<li>{h}</li>" for h in heads)
        toc = f'<nav class="toc"><div class="toc-t">本文目录</div><ol>{items}</ol></nav>'

    return f"""<main>
<div class="hero"><div class="wrap">
  <div class="kicker"><a href="../index.html">← 全部作者</a> · <a href="index.html">{esc(a['handle'])} 归档</a></div>
  <h1 class="profile-title">{esc(prof['title'])}</h1>
  <div class="profile-meta">
    <span>{esc(a['name'])}</span>
    <span>{esc(a['handle'])}</span>
    <span>{_fmt_words(prof['chars'])}</span>
    <span>阅读约 {prof['minutes']} 分钟</span>
    <span>基于 {st['total']} 条归档推文</span>
  </div>
</div></div>

<section class="block" style="border-top:none"><div class="wrap">
  {toc}
  <article class="prose">
{prof['html']}
  </article>
  <div class="profile-foot">
    <a href="index.html">← 返回 {esc(a['name'])} 的完整归档</a>
    <span>本文由本站归纳整理，内容版权归原作者</span>
  </div>
</div></section>
</main>"""


def esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
