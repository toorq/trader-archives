"""极简 Markdown → HTML。

只支持人物志实际用到的那几种语法：段落、h2/h3、引用、有序/无序列表、
分隔线、粗体、行内代码、链接。刻意不引入 markdown 依赖——为了一个静态
站多装一个包不值得，而且第三方库的默认输出会带一堆用不上的标签属性。

安全前提：转换前先整体转义 HTML，所以产出的标签只可能来自本模块，
文章里写什么都不会注入脚本。
"""

from __future__ import annotations

import re

_RE_INLINE_CODE = re.compile(r"`([^`]+)`")
_RE_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_RE_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_RE_OL = re.compile(r"^(\d{1,2})\.\s+(.*)$")
_RE_UL = re.compile(r"^[-*]\s+(.*)$")


def _esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _inline(text: str) -> str:
    """行内标记。顺序有讲究：先处理链接再处理粗体，
    否则 URL 里的下划线/星号会被误判成强调符。"""
    out = _esc(text)
    out = _RE_INLINE_CODE.sub(lambda m: f"<code>{m.group(1)}</code>", out)
    out = _RE_LINK.sub(_link, out)
    out = _RE_BOLD.sub(lambda m: f"<strong>{m.group(1)}</strong>", out)
    return out


def _link(m: re.Match) -> str:
    href = m.group(2)
    # 只放行 http(s) 与站内相对路径，挡掉 javascript: / data: 这类伪协议
    if not re.match(r"^(?:https?://|/|\.\.?/|#)", href):
        return m.group(1)
    return f'<a href="{href}">{m.group(1)}</a>'


def parse_lead(text: str) -> tuple[str, str]:
    """拆出文章标题（首行 `# `）与正文。"""
    lines = text.split("\n")
    title = ""
    if lines and lines[0].startswith("# "):
        title = lines[0][2:].strip()
        lines = lines[1:]
    return title, "\n".join(lines)


def to_html(text: str) -> str:
    lines = text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    para: list[str] = []
    list_kind = ""     # "", "ul", "ol"
    quote: list[str] = []

    def flush_para() -> None:
        nonlocal para
        if para:
            out.append(f"<p>{_inline(''.join(para))}</p>")
            para = []

    def flush_list() -> None:
        nonlocal list_kind
        if list_kind:
            out.append(f"</{list_kind}>")
            list_kind = ""

    def flush_quote() -> None:
        nonlocal quote
        if quote:
            inner = "<br>".join(_inline(q) for q in quote)
            out.append(f"<blockquote>{inner}</blockquote>")
            quote = []

    def flush_all() -> None:
        flush_para()
        flush_list()
        flush_quote()

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()

        if not stripped:
            flush_all()
            continue

        if stripped.startswith(">"):
            flush_para()
            flush_list()
            quote.append(stripped[1:].strip())
            continue

        if stripped == "---":
            flush_all()
            out.append("<hr>")
            continue

        if stripped.startswith("### "):
            flush_all()
            out.append(f"<h3>{_inline(stripped[4:])}</h3>")
            continue

        if stripped.startswith("## "):
            flush_all()
            out.append(f"<h2>{_inline(stripped[3:])}</h2>")
            continue

        m_ol = _RE_OL.match(stripped)
        m_ul = _RE_UL.match(stripped)
        if m_ol or m_ul:
            flush_para()
            flush_quote()
            want = "ol" if m_ol else "ul"
            if list_kind != want:
                flush_list()
                out.append(f"<{want}>")
                list_kind = want
            body = m_ol.group(2) if m_ol else m_ul.group(1)
            out.append(f"<li>{_inline(body)}</li>")
            continue

        # 段落续行：中文没有空格分隔，直接拼接
        flush_list()
        flush_quote()
        para.append(stripped)

    flush_all()
    return "\n".join(out)
