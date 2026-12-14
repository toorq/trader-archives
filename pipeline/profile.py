"""作者长文页面：把 content/<dir>/<slug>.md 渲染成 build/<slug>/<name>.html。

目前有两类长文，共用同一套加载/渲染逻辑：
  - 人物志（kind="profile"）：content/profiles/ → profile.html，写这人是怎样的人
  - 交易系统（kind="system"）：content/systems/  → system.html，写他怎样下单

为什么用 Markdown 存正文而不是直接写 HTML：这些内容以后大概率要改文字——
改数字、补一段、删掉不准确的说法。Markdown 改起来不需要碰模板，且能在
GitHub 上直接预览 diff。

构建器对缺失的文章是宽容的：没有 md 就不产出页面，作者页上的入口也不显示。
这样新增作者时可以先上数据，文章慢慢补。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import md
from .common import ROOT

# 中文字符按 400 字/分钟，英文按 200 词/分钟粗算；混合文本直接按字符数走
_READ_CHARS_PER_MIN = 380


@dataclass(frozen=True)
class Kind:
    """一类长文的全部差异点。除这几个字段外，两类文章的渲染逻辑完全一致。"""

    key: str            # profile / system
    folder: str         # content/ 下的目录名
    page: str           # 产出的文件名
    fallback_title: str  # md 首行没有 `# ` 时的兜底标题
    kicker: str         # 目录区里这一类的名字
    desc: str           # 页面 <meta description>
    lede: str           # 页脚返回链路上方的说明


PROFILE = Kind(
    key="profile",
    folder="profiles",
    page="profile.html",
    fallback_title="人物志",
    kicker="人物志",
    desc="的人物画像与交易策略归纳",
    lede="返回 {name} 的完整归档",
)

SYSTEM = Kind(
    key="system",
    folder="systems",
    page="system.html",
    fallback_title="交易系统",
    kicker="交易系统",
    desc="的交易系统拆解：市场 / 优势 / 入场 / 仓位 / 出场 / 资金 / 失效条件",
    lede="返回 {name} 的完整归档",
)

ALL_KINDS = (PROFILE, SYSTEM)


def path_of(kind: Kind, slug: str) -> Path:
    return ROOT / "content" / kind.folder / f"{slug}.md"


def has_doc(kind: Kind, slug: str) -> bool:
    return path_of(kind, slug).exists()


def _plain_len(text: str) -> int:
    """去掉 Markdown 标记后的正文字符数，用于估阅读时长。"""
    body = re.sub(r"[#>*`\-|\[\]()]", "", text)
    return len(re.sub(r"\s+", "", body))


def load_doc(kind: Kind, slug: str) -> dict | None:
    path = path_of(kind, slug)
    if not path.exists():
        return None
    raw = path.read_text(encoding="utf-8")
    title, body_md = md.parse_lead(raw)
    chars = _plain_len(body_md)
    return {
        "kind": kind.key,
        "page": kind.page,
        "title": title or kind.fallback_title,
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


def render_body(arc: dict, doc: dict, kind: Kind) -> str:
    """文章正文区。头部给作者身份 + 文章标题，不重复作者页已有的统计条。"""
    a, st = arc["author"], arc["stats"]

    # 目录：从 <h2> 里抽，数量少于 3 个就不生成——两个标题的目录没有意义。
    # 锚点用 h2 上的 sec-N（由 md.py 生成），不从头文本转 slug：
    # 标题里含 <strong>、全角标点、中文括号，转 slug 容易产出非法 id，
    # 而且措辞一改锚点就失效。
    heads = re.findall(r'<h2 id="(sec-\d+)">(.*?)</h2>', doc["html"])
    if not heads:  # 兼容旧产物：没有 id 时退回纯文本目录
        heads = [(None, h) for h in re.findall(r"<h2>(.*?)</h2>", doc["html"])]
    toc = ""
    if len(heads) >= 3:
        items = "".join(
            f'<li><a href="#{aid}">{h}</a></li>' if aid else f"<li>{h}</li>"
            for aid, h in heads
        )
        toc = f'<nav class="toc"><div class="toc-t">本文目录</div><ol>{items}</ol></nav>'

    # 另一类长文的入口：人物志 ↔ 交易系统互跳。页面上没有它的话，读者
    # 从「人物志」进来就再也看不到「交易系统」，两份材料的性质差别正是
    # 需要对照着看的。
    sib = next(
        (o for o in ALL_KINDS if o.key != kind.key and has_doc(o, a["slug"])), None
    )
    sib_link = (
        f'<a class="sib-link" href="{sib.page}">{sib.kicker} · '
        f'{load_doc(sib, a["slug"])["minutes"]} 分钟读完 →</a>'
        if sib
        else ""
    )

    return f"""<main>
<div class="hero"><div class="wrap">
  <div class="kicker"><a href="../index.html">← 全部作者</a> · <a href="index.html">{esc(a['handle'])} 归档</a></div>
  <h1 class="profile-title">{esc(doc['title'])}</h1>
  <div class="profile-meta">
    <span>{esc(a['name'])}</span>
    <span>{esc(a['handle'])}</span>
    <span>{_fmt_words(doc['chars'])}</span>
    <span>阅读约 {doc['minutes']} 分钟</span>
    <span>基于 {st['total']} 条归档推文</span>
  </div>
</div></div>

<section class="block" style="border-top:none"><div class="wrap">
  {toc}
  <article class="prose">
{doc['html']}
  </article>
  <div class="profile-foot">
    <a href="index.html">← {kind.lede.format(name=esc(a['name']))}</a>
    {sib_link}
    <span>本文由本站归纳整理，内容版权归原作者</span>
  </div>
</div></section>
</main>"""


# ---- 兼容旧调用点的薄封装 ----------------------------------------------
# profile.py 最早只有人物志一种，调用方（build.py / llms.py）写的是
# has_profile / load_profile / render_profile_body。保留这三个名字，
# 新增的能力走 System 版本，避免为了改名去动一圈无关代码。


def has_profile(slug: str) -> bool:
    return has_doc(PROFILE, slug)


def load_profile(slug: str) -> dict | None:
    return load_doc(PROFILE, slug)


def render_profile_body(arc: dict, prof: dict) -> str:
    return render_body(arc, prof, PROFILE)


def has_system(slug: str) -> bool:
    return has_doc(SYSTEM, slug)


def load_system(slug: str) -> dict | None:
    return load_doc(SYSTEM, slug)


def render_system_body(arc: dict, doc: dict) -> str:
    return render_body(arc, doc, SYSTEM)


def esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
