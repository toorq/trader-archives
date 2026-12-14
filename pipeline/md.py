"""极简 Markdown → HTML。

只支持文章实际用到的那几种语法：段落、h2/h3、引用、有序/无序列表、
分隔线、管道表格、粗体、行内代码、链接。刻意不引入 markdown 依赖——
为了一个静态站多装一个包不值得，而且第三方库的默认输出会带一堆用不上的
标签属性。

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
# 表格分隔行：| --- | :---: | ---: |，用来判定上一行是不是表头
_RE_TBL_SEP = re.compile(r"^\|?[\s:]*-{2,}[\s:]*(\|[\s:]*-{2,}[\s:]*)*\|?$")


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


def _cells(line: str) -> list[str]:
    """按管道符切表格单元格，去掉首尾的边框管道。"""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _aligns(sep_line: str) -> list[str]:
    """从 `| --- | :--: | ---: |` 读列对齐。窄屏下数字列右对齐比居中好认。"""
    out = []
    for c in _cells(sep_line):
        left, right = c.startswith(":"), c.endswith(":")
        out.append("center" if left and right else "right" if right else "left" if left else "")
    return out


def _table(head: list[str], aligns: list[str], rows: list[list[str]]) -> str:
    def row(cells: list[str], tag: str) -> str:
        parts = []
        for i, c in enumerate(cells):
            al = aligns[i] if i < len(aligns) else ""
            style = f' style="text-align:{al}"' if al else ""
            parts.append(f"<{tag}{style}>{_inline(c)}</{tag}>")
        return "<tr>" + "".join(parts) + "</tr>"

    body = "".join(row(r, "td") for r in rows)
    # 外层套 .tbl 让它能横向滚动：窄屏下 5 列表格直接压扁会挤成一列字
    return (
        '<div class="tbl"><table>'
        f"<thead>{row(head, 'th')}</thead>"
        f"<tbody>{body}</tbody>"
        "</table></div>"
    )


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

    i, n = 0, len(lines)
    h2_no = 0  # h2 序号，用于生成目录锚点 sec-N
    while i < n:
        line = lines[i].rstrip()
        stripped = line.strip()

        if not stripped:
            flush_all()
            i += 1
            continue

        # 表格：当前行以 | 开头，且下一行是分隔行。判定要看下一行，
        # 否则「恰好以竖线开头的普通段落」会被误当表格吞掉后续内容。
        if stripped.startswith("|") and i + 1 < n and _RE_TBL_SEP.match(lines[i + 1].strip()):
            flush_all()
            head = _cells(stripped)
            aligns = _aligns(lines[i + 1].strip())
            i += 2
            rows: list[list[str]] = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i].strip()))
                i += 1
            out.append(_table(head, aligns, rows))
            continue

        if stripped.startswith(">"):
            flush_para()
            flush_list()
            quote.append(stripped[1:].strip())
            i += 1
            continue

        if stripped == "---":
            flush_all()
            out.append("<hr>")
            i += 1
            continue

        if stripped.startswith("### "):
            flush_all()
            out.append(f"<h3>{_inline(stripped[4:])}</h3>")
            i += 1
            continue

        if stripped.startswith("## "):
            flush_all()
            # 给 h2 挂稳定锚点 sec-N，供目录跳转。用序号而不是从标题文本转
            # slug：标题里常含 <strong>、全角标点、中文括号，转换成合法 id
            # 需要一堆边界处理，而序号天然唯一且不随措辞变化而失效。
            h2_no += 1
            out.append(f'<h2 id="sec-{h2_no}">{_inline(stripped[3:])}</h2>')
            i += 1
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
            i += 1
            continue

        # 段落续行：中文没有空格分隔，直接拼接
        flush_list()
        flush_quote()
        para.append(stripped)
        i += 1

    flush_all()
    return "\n".join(out)
