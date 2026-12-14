"""生成静态站：build/index.html（总站）+ build/<slug>/index.html（作者站）。

设计取舍：
  - 首屏只渲染摘要，全文留在 data/*.json，点击"展开"再由前端填充。
    参考站把全文内联导致单页 800KB，这里首页 HTML 控制在百 KB 以内。
  - 生成产物是纯静态文件，可直接扔进 GitHub Pages / Vercel / 任意对象存储。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from .common import BUILD, DATA, ROOT, TEMPLATES, load_config, read_json, safe_slug
from .llms import write_all as write_llms
from .profile import load_profile, load_system, render_profile_body, render_system_body
from . import systems
from .shards import (
    build_list_index,
    build_search_text,
    build_shards,
    build_site_search_index,
)

CSP = (
    "default-src 'self'; "
    # jsdelivr 用于加载访问统计脚本
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self' https://cdn.jsdelivr.net; "
    "object-src 'none'; base-uri 'self'; form-action 'none'"
)

# 捐助二维码。图片走独立文件而不是内联 base64：
# 全站 38 个页面共用同一张图，内联会让每个页面多背一份（1.6 KB × 38 = 61 KB 冗余）。
# 放在 assets/donate-qr.png，根目录页用 "" 前缀、作者页用 "../" 前缀。
DONATE_QR = "assets/donate-qr.png"


def fmt_chars(n: int) -> str:
    """字数展示。少于 1 万字直接给原数，避免出现「0.1万」这种没信息量的读数。"""
    if n < 10_000:
        return f"{n}"
    return f"{n / 10000:.1f}万"


def esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def fmt_num(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1000:.1f}K"
    return str(n)


def fmt_date(iso: str) -> str:
    if not iso or len(iso) < 10:
        return "—"
    return iso[:10].replace("-", ".")


def _model_src(model: dict, rec_url: dict[str, str], rec_date: dict[str, str]) -> str:
    """观点卡的溯源行：日期 + 可点击的原文链接。

    以前这里只输出「→ 溯源推文 #1957679508255130077」纯文本，读者拿着
    19 位 id 没法核对——id 不是 URL，粘进浏览器也打不开。改成直接用
    record 里存的 url。
    """
    tid = str(model.get("tweet_id") or "")
    url = rec_url.get(tid, "")
    date = fmt_date(rec_date.get(tid, ""))
    label = "原文推文"
    tail = f"{date} · " if date and date != "—" else ""
    if not url:
        # 找不到 url 时退回 id 文本，至少保留可追溯性
        return f"→ {tail}溯源 #{esc(tid)}"
    return (
        f'→ {tail}<a href="{esc(url)}" target="_blank" rel="noopener noreferrer" '
        f'class="src">{label} ↗</a>'
    )


def shell(
    cfg: dict,
    title: str,
    description: str,
    body: str,
    depth: int,
    extra_script: str = "",
    inline_assets: bool = False,
    head_assets: str = "",
) -> str:
    """统一的 HTML 外壳。depth=0 表示在根目录。

    inline_assets=True 时把 style.css 直接写进 <style>，不再单独发一个 CSS 请求。
    作者页首屏就靠这个把往返次数从 4 次压到 1 次。
    """
    up = "../" * depth
    site = cfg["site"]
    favicon = (
        "data:image/svg+xml,"
        "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
        "%3Crect width='32' height='32' rx='7' fill='%230d1117'/%3E"
        "%3Crect x='7' y='17' width='4' height='8' rx='1' fill='%23e8a33d'/%3E"
        "%3Crect x='14' y='11' width='4' height='14' rx='1' fill='%23e8a33d'/%3E"
        "%3Crect x='21' y='7' width='4' height='18' rx='1' fill='%23e8a33d'/%3E"
        "%3C/svg%3E"
    )
    if inline_assets:
        css = (TEMPLATES / "style.css").read_text(encoding="utf-8")
        style_tag = f"<style>\n{css}\n</style>"
    else:
        style_tag = f'<link rel="stylesheet" href="{up}assets/style.css">'
    return f"""<!DOCTYPE html>
<html lang="{site.get('locale', 'zh-CN')}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="referrer" content="strict-origin-when-cross-origin">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="icon" href="{favicon}">
{style_tag}{head_assets}
<script async src="https://cdn.jsdelivr.net/npm/@tencent-ai/workbuddy-analytics@latest/lib/analytics.global.js"></script>
</head>
<body>
<header class="topbar">
  <div class="wrap">
    <a class="brandmark" href="{up}index.html"><span class="dot"></span>{esc(site['title'])}</a>
    <nav class="topnav">
      <a href="{up}index.html">全部作者</a>
      <a href="{up}search.html">跨作者检索</a>
      <a href="{up}llms.txt">llms.txt</a>
    </nav>
  </div>
</header>
{body}
<footer>
  <div class="wrap foot-line">
    <span>{esc(site['title'])} · 由本地流水线自动生成 · 内容版权归原作者</span>
    <span>生成于 {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}</span>
  </div>
  <div class="wrap">
    <details class="donate">
      <summary>
        <span class="donate-ico" aria-hidden="true">♥</span>
        这些归档帮到了你？请作者喝杯咖啡
      </summary>
      <div class="donate-body">
        <img src="{up}{DONATE_QR}" alt="微信捐助二维码" width="200" height="200" decoding="async">
        <div class="donate-copy">
          <p>这个站点是一个人手工整理的：把每位交易员几千条推文扒下来、去重、分级、分板块，再一条条写出人物志和交易系统拆解。</p>
          <p>不接广告、不卖课、不导流。如果它替我省下了一点翻推文的时间，欢迎扫码，金额随意，一块也是心意。</p>
          <p class="donate-tip">长按或右键保存图片，也可用微信「扫一扫」从相册识别。</p>
        </div>
      </div>
    </details>
  </div>
</footer>
{extra_script}
</body>
</html>
"""


def site_totals(archives: list[dict]) -> dict:
    """全站口径的聚合数字。首页统计头部与 llms.txt 都用这一份，避免两处各算一遍。"""
    grades = {"S": 0, "A": 0, "B": 0, "C": 0}
    years: dict[str, int] = {}
    sec_keys: set[str] = set()
    first, last = "", ""
    for arc in archives:
        st = arc["stats"]
        grades["S"] += st["s"]
        grades["A"] += st["a"]
        grades["B"] += st["b"]
        grades["C"] += max(0, st["total"] - st["s"] - st["a"] - st["b"])
        for sec in arc["sections"]:
            sec_keys.add(sec["key"])
        for rec in arc["records"]:
            y = rec["created_at"][:4]
            if y:
                years[y] = years.get(y, 0) + 1
        fd, ld = st.get("first_date", ""), st.get("last_date", "")
        if fd and (not first or fd < first):
            first = fd
        if ld and (not last or ld > last):
            last = ld
    return {
        "total": sum(a["stats"]["total"] for a in archives),
        "chars": sum(a["stats"]["chars"] for a in archives),
        "models": sum(a["stats"]["models"] for a in archives),
        "authors": len(archives),
        "sections": len(sec_keys),
        "grades": grades,
        "years": dict(sorted(years.items())),
        "first": first,
        "last": last,
    }


def stats_header(t: dict) -> str:
    """首页统计头部。

    结构分三层：主数字 → 指标行 → 两条分布图（等级 / 年份）。
    等级用堆叠条，因为四项之和就是总量，堆叠能同时表达占比和绝对值；
    年份用柱状，因为要读的是"逐年归档量的形状"，占比没有意义。
    """
    total = t["total"]
    grades = t["grades"]
    span = ""
    if t["first"] and t["last"]:
        span = f"{fmt_date(t['first'])} – {fmt_date(t['last'])}"

    # 等级堆叠条：宽度按占比，最小 1% 以免零星等级完全消失
    bars = []
    for g in ("S", "A", "B", "C"):
        n = grades[g]
        if not n:
            continue
        pct = n / total * 100 if total else 0
        bars.append(
            f'<span class="gbar-{g}" style="width:{max(pct, 0.8):.2f}%" '
            f'title="{g} 级 {n} 条 · {pct:.1f}%"></span>'
        )
    legend = "".join(
        f'<span class="gleg"><i class="gdot gbar-{g}"></i>{g} '
        f'<b>{grades[g]:,}</b>'
        f'<em>{grades[g] / total * 100:.0f}%</em></span>'
        for g in ("S", "A", "B", "C")
        if grades[g]
    )

    # 年份柱：只画有数据的年份，高度按峰值归一
    years = t["years"]
    peak = max(years.values()) if years else 1
    ybars = "".join(
        f'<div class="ycol" title="{y} 年 · {n} 条">'
        f'<div class="ytrack"><span style="height:{max(6, round(n / peak * 100))}%"></span></div>'
        f"<i>{y[2:]}</i></div>"
        for y, n in years.items()
    )

    kpis = [
        (fmt_num(t["authors"]), "收录作者"),
        (fmt_num(grades["S"]), "S 级精选"),
        (fmt_num(t["models"]), "核心观点"),
        (fmt_num(t["sections"]), "主题板块"),
        (fmt_chars(t["chars"]), "已归档字数"),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><div class="kpi-n">{v}</div><div class="kpi-l">{esc(l)}</div></div>'
        for v, l in kpis
    )

    return f"""<div class="dash">
  <div class="dash-main">
    <div class="dash-num">{total:,}</div>
    <div class="dash-cap">条推文已去重、分区、分级归档</div>
    <div class="dash-span">{esc(span)}</div>
  </div>
  <div class="dash-kpis">{kpi_html}</div>
  <div class="dash-charts">
    <div class="dash-chart">
      <div class="chart-h">分级构成<span>按 S / A / B / C 占比</span></div>
      <div class="gbar">{''.join(bars)}</div>
      <div class="glegend">{legend}</div>
    </div>
    <div class="dash-chart">
      <div class="chart-h">逐年归档量<span>单位：条</span></div>
      <div class="ybars">{ybars}</div>
    </div>
  </div>
</div>"""


def render_home(cfg: dict, archives: list[dict]) -> str:
    site = cfg["site"]
    totals = site_totals(archives)

    cards = []
    for arc in archives:
        a, st = arc["author"], arc["stats"]
        # 有文章才显示入口，避免点了 404
        prof = load_profile(a["slug"])
        sysdoc = load_system(a["slug"])
        # 两份长文并排：人物志讲「他是谁」，交易系统讲「他怎么下单」，
        # 读者的用途完全不同，单给一个入口会让另一个永远没人点。
        # 卡片整体就是一个 <a>，所以这里只写文案，不重复挂链接。
        items = [(prof, "人物志"), (sysdoc, "交易系统")]
        doc_links = "".join(
            f'<div class="profile-link">{label} · {doc["minutes"]} 分钟读完 →</div>'
            for doc, label in items
            if doc
        )
        if doc_links:
            doc_links = f'<div class="doc-links">{doc_links}</div>'
        sys_brief = systems.brief(a["slug"])
        sys_block = (
            f'<div class="sys-brief"><span class="sys-brief-k">交易系统</span>{esc(sys_brief)}</div>'
            if sys_brief
            else ""
        )
        cards.append(
            f"""<a class="author-card" href="{a['slug']}/index.html">
  <div class="author-head">
    <div class="avatar">{esc(a['name'][:1])}</div>
    <div><div class="author-name">{esc(a['name'])}</div>
    <div class="author-handle">{esc(a['handle'])}</div></div>
  </div>
  <div class="author-focus">{esc(a['focus'])}</div>
  {sys_block}
  <div class="author-meta">
    <span>归档 <b>{st['total']}</b></span>
    <span>S <b>{st['s']}</b></span>
    <span>A <b>{st['a']}</b></span>
    <span>观点 <b>{st['models']}</b></span>
  </div>
  {doc_links}
</a>"""
        )

    # 板块总览：把各作者的板块计数聚合成一张分布表
    agg: dict[str, dict] = {}
    for arc in archives:
        for sec in arc["sections"]:
            node = agg.setdefault(
                sec["key"], {"label": sec["label"], "desc": sec["desc"], "count": 0, "authors": 0}
            )
            node["count"] += sec["count"]
            node["authors"] += 1
    ordered = sorted(agg.values(), key=lambda n: -n["count"])
    peak = ordered[0]["count"] if ordered else 1
    section_matrix = "".join(
        f"""<div class="sec-row">
  <div class="sec-name">{esc(n['label'])}</div>
  <div class="sec-bar"><span style="width:{max(3, round(n['count'] / peak * 100))}%"></span></div>
  <div class="sec-num">{n['count']}</div>
  <div class="sec-auth">{n['authors']} 位</div>
</div>"""
        for n in ordered
    ) or '<div class="empty">暂无数据</div>'

    body = f"""<main>
<div class="hero"><div class="wrap">
  <div class="kicker">Trader Archive · 自动归档</div>
  <h1>{esc(site['title'])}</h1>
  <p class="lede">{esc(site['description'])}</p>
  <form class="hero-search" action="search.html" method="get">
    <input class="search" type="search" name="q" placeholder="跨全部作者检索关键词，比如「资金费率」「止损」…" autocomplete="off">
    <button class="btn" type="submit">检索</button>
  </form>
</div></div>

<div class="wrap">
  {stats_header(totals)}
</div>

<section class="block" id="authors"><div class="wrap">
  <h2>收录作者<span class="sub">点击进入完整分类归档</span></h2>
  <div class="author-grid" style="margin-top:20px">{''.join(cards)}</div>
</div></section>

<section class="block" id="sections"><div class="wrap">
  <h2>板块总览<span class="sub">全站内容的主题分布</span></h2>
  <div class="section-matrix">{section_matrix}</div>
</div></section>
</main>"""
    return shell(cfg, site["title"], site["description"], body, depth=0, inline_assets=True)


def _fm(n: int) -> str:
    """与 templates/search.js 里的 fm() 保持一致，保证预渲染和前端重绘外观相同。"""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def search_card(r: dict) -> str:
    """检索页卡片。字段来自 shards.build_site_search_index 的轻量记录。

    必须和 templates/search.js 的 card() 输出结构一致，
    否则首屏预渲染与用户输入后的重绘会出现样式跳动。
    """
    d = r.get("d") or ""
    date = f"{d[:4]}.{d[4:6]}.{d[6:]}" if len(d) == 8 else d
    metrics = f"<span>{_fm(r['m'][0])} 赞</span>"
    if len(r["m"]) > 1 and r["m"][1]:
        metrics += f"<span>{_fm(r['m'][1])} 阅</span>"
    return (
        f'<article class="tweet g-{r["g"]}">'
        f'<div class="tweet-top">'
        f'<a class="author-tag" href="{r["a"]}/index.html">{esc(r["n"])}</a>'
        f'<span class="grade {r["g"]}">{r["g"]}</span>'
        f'<span class="sec-label">{esc(r["l"])}</span>'
        f'<span>{date}</span>'
        f"</div>"
        f'<div class="tweet-body clamped">{esc(r["x"])}</div>'
        f'<div class="tweet-foot">'
        f'<span class="metrics">{metrics}</span>'
        f'<span class="spacer"></span>'
        f'<a href="{r["a"]}/index.html">进入该站 →</a>'
        f"</div>"
        f"</article>"
    )


def render_search(cfg: dict, archives: list[dict], items: list[dict] | None = None) -> str:
    """跨作者检索页。

    首屏不下载 search-index.json（gzip 573 KB），而是把「默认视图前 20 条」
    直接渲染成 HTML。用户改关键词或切筛选时才去拉全量索引。
    首页搜索框提交 ?q=关键词 时，同样是先出静态结果再由前端细化——
    宁可多显示几条不精确的，也不要让用户盯着空白等 573 KB。
    """
    site = cfg["site"]
    author_chips = '<button class="chip on" data-author="all">全部作者</button>'
    for arc in archives:
        a = arc["author"]
        author_chips += (
            f'<button class="chip" data-author="{esc(a["slug"])}">'
            f'{esc(a["name"])}<span class="cnt">{arc["stats"]["total"]}</span></button>'
        )

    grade_chips = (
        '<button class="chip on" data-grade="all">全部等级</button>'
        '<button class="chip" data-grade="S">S 级</button>'
        '<button class="chip" data-grade="A">A 级</button>'
        '<button class="chip" data-grade="B">B 级</button>'
        '<button class="chip" data-grade="C">C 级</button>'
    )

    # 全站索引：只放摘要与检索用的小写文本，不含全文
    total = sum(len(arc["records"]) for arc in archives)

    # 预渲染首屏：按 S→A→B→C 排序取前 20 条
    pre = (items or [])[:20]
    order = {"S": 0, "A": 1, "B": 2, "C": 3}
    pre = sorted(pre, key=lambda r: (order.get(r["g"], 4), -r["m"][0]))[:20]
    boot_cards = "".join(search_card(r) for r in pre)
    boot_stat = f"共 {total} 条" if total else ""
    stat_style = "font-size:12.5px;color:var(--text-3);font-family:var(--mono);margin-left:auto"

    body = f"""<main>
<div class="hero" style="padding-bottom:22px"><div class="wrap">
  <div class="kicker"><a href="index.html">← 返回总站</a></div>
  <h1 style="font-size:26px">跨作者检索</h1>
  <p class="lede">在全部 {len(archives)} 位作者、{total} 条推文中查找。结果按分级排序。</p>
</div></div>

<div class="wrap">
  <div class="toolbar">
    <input class="search" id="q" type="search" placeholder="输入关键词…" autocomplete="off">
  </div>
  <div class="toolbar">
    <div class="chips" id="author-chips">{author_chips}</div>
  </div>
  <div class="toolbar">
    <div class="chips" id="grade-chips">{grade_chips}</div>
    <span id="result-stat" style="{stat_style}">{boot_stat}</span>
  </div>
  <div class="tweets" id="list">{boot_cards}</div>
  <div class="empty" id="empty" style="display:none">没有匹配结果，换个关键词试试</div>
  <div style="text-align:center;margin:24px 0 40px">
    <button class="chip" id="more" style="display:none">加载更多</button>
  </div>
</div>
</main>"""

    # 内联 search.js：首屏从 3 个请求降到 1 个。
    # 这点体积（gzip ~1KB）换一次往返，在当前链路抖动下是划算的。
    searchjs = (TEMPLATES / "search.js").read_text(encoding="utf-8")
    script = f"<script>\n{searchjs}\n</script>"
    return shell(
        cfg,
        f"跨作者检索 · {site['title']}",
        "在全部作者归档中检索关键词",
        body,
        depth=0,
        extra_script=script,
        inline_assets=True,
    )


def render_author(cfg: dict, arc: dict, boot: dict) -> str:
    """boot 里带 meta（全量元数据）与 first_chunk（第一块摘要），直接内联首屏。

    这样首屏只有一个 HTML 请求：不用等 style.css、app.js、list-index.json、
    ex/0.json 四次串行往返。gzip 总量不变，但往返次数从 4 降到 1。
    """
    site = cfg["site"]
    a, st = arc["author"], arc["stats"]
    records = arc["records"]
    per_page = site.get("per_page", 12)
    sections = arc["sections"]
    sec_chips = '<button class="chip on" data-sec="all">全部<span class="cnt">%d</span></button>' % len(records)
    for pos, sec in enumerate(sections):
        sec_chips += (
            f'<button class="chip" data-sec="{pos}" data-label="{esc(sec["label"])}">{esc(sec["label"])}'
            f'<span class="cnt">{sec["count"]}</span></button>'
        )

    grade_counts: dict[str, int] = {}
    for r in records:
        grade_counts[r["grade"]] = grade_counts.get(r["grade"], 0) + 1
    grade_chips = f'<button class="chip on" data-grade="all">全部等级<span class="cnt">{len(records)}</span></button>'
    for g in ("S", "A", "B", "C"):
        if grade_counts.get(g):
            grade_chips += f'<button class="chip" data-grade="{g}">{g} 级<span class="cnt">{grade_counts[g]}</span></button>'

    # 模型卡片要给能直接点开的原文链接。id 从 records 里查而不是自己拼，
    # 因为 handle 大小写、账号改名都会让硬拼的 URL 失效。
    rec_url = {r["id"]: r.get("url", "") for r in records}
    rec_date = {r["id"]: r.get("created_at", "") for r in records}
    models_html = "".join(
        f"""<div class="model"><span class="ref">{esc(m['ref'])}</span>{esc(m['text'])}
<span class="sec">{_model_src(m, rec_url, rec_date)}</span></div>"""
        for m in arc["models"]
    ) or '<div class="empty">语料不足，暂未抽取到核心观点</div>'

    statbar = "".join(
        f'<div class="stat"><div class="n">{v}</div><div class="l">{esc(l)}</div></div>'
        for v, l in [
            (st["total"], "归档推文"),
            (st["s"], "S 级"),
            (st["a"], "A 级"),
            (st["b"], "B 级"),
            (fmt_chars(st['chars']), "总字数"),
            (st["models"], "核心观点"),
        ]
    )

    date_range = f"{fmt_date(st['first_date'])} — {fmt_date(st['last_date'])}"

    prof = load_profile(a["slug"])
    sysdoc = load_system(a["slug"])
    btns = "".join(
        f'<a class="btn" href="{href}">{label} · {doc["minutes"]} 分钟</a>'
        for doc, label, href in (
            (prof, "阅读人物志", "profile.html"),
            (sysdoc, "交易系统拆解", "system.html"),
        )
        if doc
    )
    prof_link = f'<div class="btn-row">{btns}</div>' if btns else ""

    body = f"""<main>
<div class="hero"><div class="wrap">
  <div class="kicker"><a href="../index.html">← 全部作者</a> · {esc(date_range)}</div>
  <h1>{esc(a['name'])} <span style="font-size:16px;color:var(--text-3);font-family:var(--mono);font-weight:400">{esc(a['handle'])}</span></h1>
  <p class="lede">{esc(a['focus'])}</p>
  {prof_link}
</div></div>

<div class="wrap"><div class="statbar">{statbar}</div></div>

{systems.render(a['slug'], a['handle'], rec_date)}

<section class="block"><div class="wrap">
  <h2>核心观点模型<span class="sub">从原推中抽取的判断句，可溯源</span></h2>
  <div class="models" style="margin-top:18px">{models_html}</div>
</div></section>

<section class="block"><div class="wrap">
  <h2>全量归档<span class="sub">按板块与等级筛选，支持全文检索</span></h2>
  <div class="toolbar">
    <input class="search" id="q" type="search" placeholder="搜索原文关键词…" autocomplete="off">
  </div>
  <div class="toolbar"><div class="chips" id="sec-chips">{sec_chips}</div></div>
  <div class="toolbar">
    <div class="chips" id="grade-chips">{grade_chips}</div>
    <span id="result-stat" style="font-size:12.5px;color:var(--text-3);font-family:var(--mono);margin-left:auto"></span>
  </div>
  <div class="tweets" id="list"></div>
  <div class="empty" id="empty" style="display:none">没有匹配的推文，换个条件试试</div>
  <div style="text-align:center;margin-top:24px">
    <button class="chip" id="more" style="display:none">加载更多</button>
  </div>
</div></section>
</main>"""

    data = {
        "author": a,
        "stats": st,
        "labels": [s["label"] for s in sections],
        "secs": [s["key"] for s in sections],
        "total": len(records),
        "perPage": per_page,
        # 内联元数据：省掉 list-index.json 这一次往返
        "rows": boot["meta"]["rows"],
        "chunkSize": boot["meta"]["chunkSize"],
        # 内联首块摘要：省掉 ex/0.json 这一次往返
        "boot": boot["first_chunk"],
    }
    inline = (
        "<script>window.ARCHIVE="
        + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        + ";</script>"
    )
    appjs = (TEMPLATES / "app.js").read_text(encoding="utf-8")
    script = f"{inline}\n<script>\n{appjs}\n</script>"
    return shell(
        cfg,
        f"{a['name']} {a['handle']} · {site['title']}",
        a["focus"],
        body,
        depth=1,
        extra_script=script,
        inline_assets=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成静态站")
    parser.add_argument("--clean", action="store_true", help="构建前清空 build/")
    args = parser.parse_args(argv)

    cfg = load_config()
    if args.clean and BUILD.exists():
        shutil.rmtree(BUILD)

    # 只构建 config 里列出的作者，避免历史产物残留
    archives = []
    for author in cfg["authors"]:
        slug = safe_slug(author["slug"])
        arc = read_json(DATA / slug / "archive.json")
        if not arc:
            print(f"! {slug} 缺少 archive.json，先跑 collect + analyze")
            continue
        archives.append(arc)

    if not archives:
        print("没有可构建的数据")
        return 1

    BUILD.mkdir(parents=True, exist_ok=True)
    # 所有页面（首页 / 作者页 / 检索页）都已内联 style.css 与脚本，
    # 不再产出 assets/ 目录：留着只是一份没人引用的 25 KB 死文件。
    # 模板文件仍在 templates/，改完重跑即可。
    #
    # 例外是捐助二维码：它必须作为独立资源，38 个页面共用一份。
    # 内联进 HTML 会让每个页面各背一份 base64，纯属浪费。
    asset_src = TEMPLATES / "assets"
    if asset_src.is_dir():
        shutil.copytree(asset_src, BUILD / "assets", dirs_exist_ok=True)

    (BUILD / "index.html").write_text(render_home(cfg, archives), encoding="utf-8")
    (BUILD / ".nojekyll").write_text("", encoding="utf-8")

    for arc in archives:
        slug = arc["author"]["slug"]
        out = BUILD / slug
        out.mkdir(exist_ok=True)
        # 全文按板块分片；摘要索引与检索正文都外置，页面体积与数据量解耦。
        # 索引要在页面之前生成，因为首屏要把 meta + 首块摘要内联进去。
        info = build_shards(arc["records"], out, slug)
        arc["_shards"] = info["shards"]
        idx_info = build_list_index(arc["records"], arc["sections"], out)
        build_search_text(arc["records"], out)
        (out / "index.html").write_text(render_author(cfg, arc, idx_info), encoding="utf-8")
        # 人物志 / 交易系统：有 Markdown 才产出页面，入口在 render_author 里同步判断
        for doc, page, desc, renderer in (
            (load_profile(slug), "profile.html",
             f"{arc['author']['name']} 的人物画像与交易策略归纳", render_profile_body),
            (load_system(slug), "system.html",
             f"{arc['author']['name']} 的交易系统拆解", render_system_body),
        ):
            if not doc:
                continue
            (out / page).write_text(
                shell(
                    cfg,
                    f"{doc['title']} · {cfg['site']['title']}",
                    desc,
                    renderer(arc, doc),
                    depth=1,
                    inline_assets=True,
                ),
                encoding="utf-8",
            )
        for name in (
            f"{slug}_tweets.csv",
            f"{slug}_featured.csv",
            f"{slug}_mental_models.csv",
        ):
            src = DATA / slug / name
            if src.exists():
                shutil.copy(src, out / name)

    # 检索索引先建，检索页要拿它预渲染首屏 20 条
    search_stats = build_site_search_index(archives, BUILD)
    (BUILD / "search.html").write_text(
        render_search(cfg, archives, search_stats["items"]), encoding="utf-8"
    )

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config_title": cfg["site"]["title"],
        "authors": [
            {
                "slug": a["author"]["slug"],
                "name": a["author"]["name"],
                "handle": a["author"]["handle"],
                **{k: a["stats"][k] for k in ("total", "s", "a", "b", "chars", "models")},
            }
            for a in archives
        ],
    }
    (BUILD / "build-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    write_llms(cfg, archives, BUILD)

    sizes = {p.relative_to(BUILD): p.stat().st_size for p in BUILD.rglob("*") if p.is_file()}
    print(f"[build] 输出 {len(archives)} 个作者站 + 总站 → {BUILD}")
    for name, size in sorted(sizes.items(), key=lambda kv: -kv[1])[:6]:
        print(f"  {size / 1024:7.1f} KB  {name}")
    home_kb = (BUILD / "index.html").stat().st_size / 1024
    print(f"[build] 首页 {home_kb:.1f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
