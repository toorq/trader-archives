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
from . import logo
from .seo import head as seo_head
from .seo import (
    ld_article,
    ld_author,
    ld_home,
    ld_search,
    write_indexnow_key,
    write_feed,
    write_robots,
    write_sitemap,
)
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


def _rail(cfg: dict, up: str, extra: str = "", archives: list[dict] | None = None, current: str = "") -> str:
    """左侧固定栏。全站只在这里注入一次 —— shell() 是唯一被所有页面共用的外壳，
    在 render_home / render_search / render_author / profile.render_body 四处各写
    一遍的话，迟早会有一处漏改。

    捐助模块也放这里，而不是页脚：页脚在长文底下压着九千多像素，没人滚到底。
    """
    site = cfg["site"]
    brand = site["title"]
    # 站名里通常带一个中文名 + 一个拉丁名，拆开排版：中文做主体，拉丁名做小字副标。
    parts = brand.split()
    cn, latin = (parts[0], " ".join(parts[1:])) if len(parts) > 1 else (brand, "")

    # 巨鳄清单作为「全部巨鳄」的下级：读者在任何一个页面都能横向换人看，
    # 不必先回首页再点一次。当前页面对应的人高亮，让人知道自己站在哪。
    #
    # 用滚动容器限高而不是折叠：折叠后「直接选择某个巨鳄」要多点一次，
    # 与这个层级的目的相反；而 12 个名字全展开会把捐助卡挤出侧栏首屏，
    # 所以给列表单独限高滚动，两件事都保住。
    rows = []
    for arc in archives or []:
        a, st = arc["author"], arc["stats"]
        is_cur = a["slug"] == current
        # f-string 里嵌带引号的属性拼装可读性极差，且不同 Python 版本对
        # 表达式内反斜杠转义的处理不一致，这里先算成变量再插值。
        cls = ' class="cur" aria-current="page"' if is_cur else ""
        rows.append(
            f'<a href="{up}{a["slug"]}/index.html"{cls}>'
            f'<span class="ra-nm">{esc(a["name"])}</span>'
            f'<b class="ra-cn">{st["total"]:,}</b>'
            f"</a>"
        )
    croc_list = (
        '<div class="railauth"><div class="railauth-t">巨鳄名册</div>'
        + "".join(rows)
        + "</div>"
        if rows
        else ""
    )

    # 当前巨鳄可能排在名册第 8 位之后，而短屏下名册只显示得下 4~7 行，
    # 高亮行就落在滚动区外 —— 侧栏看着像「没标出我在哪」。
    # 这里在首屏绘制后把它滚进可视区（行为用 instant，避免页面加载时
    # 出现一段莫名的自动滚动动画）。用 try 兜住老浏览器，失败不影响正文。
    croc_sync_script = (
        """<script>
try{var c=document.querySelector('.railauth a.cur');
if(c){var b=c.parentNode,r=c.getBoundingClientRect(),br=b.getBoundingClientRect();
if(r.top<br.top||r.bottom>br.bottom){b.scrollTop=c.offsetTop-b.clientHeight/2+c.offsetHeight/2;}}}
catch(e){}
</script>"""
        if current
        else ""
    )

    return f"""<aside class="rail">
  <div class="rail-in">
    <a class="brandmark" href="{up}index.html">
      {logo.mark()}
      <span class="bm-txt">
        <b class="bm-name">{esc(cn)}</b>
        <i class="bm-sub">{esc(latin or site.get('subtitle', ''))}</i>
      </span>
    </a>

    <nav class="raillink">
      <a href="{up}index.html"><span class="rl-k">01</span>全部巨鳄<span class="rl-n">{len(archives or [])}</span></a>
      {croc_list}
      <a href="{up}search.html"><span class="rl-k">02</span>跨作者检索</a>
      <a href="{up}llms.txt"><span class="rl-k">03</span>llms.txt</a>
    </nav>

    {extra}

    <div class="rail-bot">
      <div class="rail-donate" data-donate="rail">
        <div class="rd-h"><span class="rd-ico" aria-hidden="true">♥</span>请作者喝杯咖啡</div>
        <a class="rd-qr" href="{up}{DONATE_QR}" target="_blank" rel="noopener">
          <img src="{up}{DONATE_QR}" alt="微信捐助二维码" width="196" height="196" decoding="async">
        </a>
        <p class="rd-copy">手工扒推文、去重分级、逐条拆解。<br>不接广告不卖课，扫码随意。</p>
      </div>
      <div class="rail-meta">
        <span>{esc(site.get('owner', {}).get('name', ''))}</span>
        <span>自动生成</span>
      </div>
    </div>
  </div>
</aside>{croc_sync_script}"""


def shell(
    cfg: dict,
    title: str,
    description: str,
    body: str,
    depth: int,
    extra_script: str = "",
    inline_assets: bool = False,
    head_assets: str = "",
    rail_extra: str = "",
    seo: dict | None = None,
    archives: list[dict] | None = None,
    current: str = "",
) -> str:
    """统一的 HTML 外壳。depth=0 表示在根目录。

    inline_assets=True 时把 style.css 直接写进 <style>，不再单独发一个 CSS 请求。
    作者页首屏就靠这个把往返次数从 4 次压到 1 次。

    seo 传 seo.head() 需要的参数（path / jsonld / keywords 等）。
    必须在这里统一注入：SEO 标签散到四个渲染入口各写一遍，站点名一改
    就会有页面漏改，搜索引擎会把它们当成不同站点、各自稀释权重。

    archives / current 供侧栏渲染巨鳄名册与当前项高亮。不传 archives 时
    名册整块不出现（作者站之外的场景），也方便单独调试外壳。
    """
    up = "../" * depth
    site = cfg["site"]
    favicon = logo.favicon_uri()
    if inline_assets:
        css = (TEMPLATES / "style.css").read_text(encoding="utf-8")
        style_tag = f"<style>\n{css}\n</style>"
    else:
        style_tag = f'<link rel="stylesheet" href="{up}assets/style.css">'

    seo_tags = ""
    if seo is not None:
        seo_tags = seo_head(
            cfg,
            title=title,
            description=description,
            path=seo.pop("path"),
            **seo,
        )

    return f"""<!DOCTYPE html>
<html lang="{site.get('locale', 'zh-CN')}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="referrer" content="strict-origin-when-cross-origin">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<meta name="theme-color" content="#07080b">
<link rel="icon" href="{favicon}">
<link rel="alternate" type="application/rss+xml" title="{esc(site['title'])} · 最新长文" href="{up}feed.xml">
{seo_tags}
{style_tag}{head_assets}
<script async src="https://cdn.jsdelivr.net/npm/@tencent-ai/workbuddy-analytics@latest/lib/analytics.global.js"></script>
</head>
<body>
{_rail(cfg, up, rail_extra, archives=archives, current=current)}
<div class="stage">
<header class="topbar">
  <div class="wrap">
    <a class="brandmark" href="{up}index.html">{logo.mark("croc-mark sm")}<b>{esc(site['title'])}</b></a>
    <nav class="topnav">
      <a href="{up}index.html">作者</a>
      <a href="{up}search.html">检索</a>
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
    <details class="donate" data-donate="foot">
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
</div>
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
        (fmt_num(t["authors"]), "在册巨鳄"),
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


def ticker(archives: list[dict]) -> str:
    """首屏底部的滚动席位条。

    内容是真数据（作者 / 归档量 / S 级数），不是装饰文案 —— 装饰性的
    跑马灯只是噪音，真数据才有「交易大厅大屏」的意味。

    实现要点：
      - 内容重复两遍，位移到 -50% 正好接上首帧，视觉上无缝；
      - 用 CSS 动画而非 JS，静态站不必为首屏装饰引脚本；
      - prefers-reduced-motion 下停掉动画（前庭敏感用户会不适）。
    """
    items = []
    for arc in archives:
        a, st = arc["author"], arc["stats"]
        cls = "up" if st["s"] >= 3 else ("dn" if st["total"] < 100 else "")
        arrow = "▲" if cls == "up" else ("▼" if cls == "dn" else "●")
        items.append(
            f'<span class="tick"><b>{esc(a["name"])}</b>'
            f'<span class="{cls}">{arrow}</span>'
            f'<i>{st["total"]}</i> 条 · S<i>{st["s"]}</i></span>'
        )
    row = "".join(items)
    return f'<div class="ticker"><div class="ticker-track">{row}{row}</div></div>'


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
  <div class="kicker"><span class="kc-bar"></span>{esc(site.get('tagline', 'Trader Archive · 自动归档'))}</div>
  <h1 class="masthead">{esc(site['title'])}<span class="masthead-sub">{esc(site.get('h1_sub', '加密货币交易员推文归档'))}</span></h1>
  <div class="hero-rule"><span></span><i>{esc(site.get('since', ''))} · {totals['total']:,} 条原始语料 · {totals['authors']} 位交易员</i></div>
  <p class="lede">{esc(site['description'])}</p>
  <form class="hero-search" action="search.html" method="get">
    <input class="search" type="search" name="q" placeholder="跨全部巨鳄检索关键词，比如「资金费率」「止损」…" autocomplete="off">
    <button class="btn" type="submit">检索</button>
  </form>
</div></div>

<div class="wrap">
  {stats_header(totals)}
</div>

{ticker(archives)}

<section class="block" id="authors"><div class="wrap">
  <h2>全部巨鳄<span class="sub">点击进入完整分类归档</span></h2>
  <div class="author-grid" style="margin-top:20px">{''.join(cards)}</div>
</div></section>

<section class="block" id="sections"><div class="wrap">
  <h2>板块总览<span class="sub">全站内容的主题分布</span></h2>
  <div class="section-matrix">{section_matrix}</div>
</div></section>
</main>"""
    # 首页 description 要带真实数字与核心关键词：搜索结果里只有这两行字
    # 决定用户点不点。站点 slogan 那种抽象句子在 SERP 里没有信息量。
    desc = (
        f"收录 {totals['authors']} 位实战交易员的 {totals['total']:,} 条公开推文，"
        f"共 {fmt_chars(totals['chars'])}字，按仓位管理、止损、资金费率、"
        f"心态等 {totals['sections']} 个主题分区并分级归档，支持全文检索与原文溯源。"
    )
    # 关键词按作者名与高频主题生成：读者实际会搜「熬鹰资本 推文」「资金费率 交易员」
    # 这类长尾，而不是搜站名。站名太新，短期没有搜索量。
    names = "、".join(a["author"]["name"].split()[0] for a in archives[:8])
    keywords = (
        f"{site['title']},交易员推文,加密货币交易,合约交易,资金费率,止损,仓位管理,"
        f"交易系统,实盘复盘,{names}"
    )
    return shell(
        cfg,
        # 首页 title 用 title_seo 而不是纯站名：站名 10 个字、零关键词，
        # 而首页是全站权重最高的页面。用户实际搜的是「交易员推文」「交易系统拆解」
        # 这类词，不是搜一个刚上线、还没搜索量的新站名。
        # 侧栏与页头仍显示 site['title']，品牌感不受影响。
        site.get("title_seo") or site["title"],
        desc,
        body,
        depth=0,
        inline_assets=True,
        archives=archives,
        seo={
            "path": "index.html",
            "jsonld": ld_home(cfg, archives),
            "keywords": keywords,
        },
    )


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
    author_chips = '<button class="chip on" data-author="all">全部巨鳄</button>'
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
        f"在 {len(archives)} 位交易员的 {total} 条推文中按关键词检索，"
        f"支持按作者与 S/A/B/C 分级筛选，结果可溯源到原推。",
        body,
        depth=0,
        extra_script=script,
        inline_assets=True,
        archives=archives,
        seo={
            "path": "search.html",
            "jsonld": ld_search(cfg),
            # 检索结果页没有独立内容，是被大量组合参数命中的薄页面。
            # 让它 follow 但不 index，避免产生成千上万个「几乎一样」的入口，
            # 否则站内权重会被这些空壳页稀释（这是搜索站最常见的自杀方式）。
            "noindex": True,
            "keywords": f"{site['title']},交易员推文检索,关键词检索,全文搜索",
        },
    )


def render_author(cfg: dict, arc: dict, boot: dict, archives: list[dict] | None = None) -> str:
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
  <div class="kicker"><a href="../index.html">← 全部巨鳄</a> · {esc(date_range)}</div>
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
    # 作者页 title 走「姓名 + @handle + 关键词」：读者搜的是人名和账号，
    # 不是站名。handle 必须进 title，因为 X 上的账号名和显示名经常不一致，
    # 有人只记得 @thankUcrypto 不记得中文名。
    sec_names = "、".join(s["label"] for s in sections[:5])
    return shell(
        cfg,
        f"{a['name']} {a['handle']} 推文归档",
        f"{a['name']}（{a['handle']}）的 {st['total']} 条公开推文归档，"
        f"其中 {st['s']} 条 S 级精选，覆盖 {sec_names} 等主题，"
        f"时间跨度 {fmt_date(st['first_date'])} 至 {fmt_date(st['last_date'])}。",
        body,
        depth=1,
        extra_script=script,
        inline_assets=True,
        archives=archives,
        current=a["slug"],
        seo={
            "path": f"{a['slug']}/index.html",
            "jsonld": ld_author(cfg, arc),
            "og_type": "profile",
            "keywords": (
                f"{a['name']},{a['handle'].lstrip('@')},交易员推文,"
                f"实盘记录,{sec_names},交易系统,{site['title']}"
            ),
        },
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

    # 记录每位作者实际产出的长文页，sitemap 只收录真实存在的页面
    docs_of: dict[str, list[str]] = {}
    # RSS 条目：每篇长文一条，最后按日期倒序取最近 N 篇
    feed_entries: list[dict] = []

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
        (out / "index.html").write_text(
            render_author(cfg, arc, idx_info, archives), encoding="utf-8"
        )
        # 人物志 / 交易系统：有 Markdown 才产出页面，入口在 render_author 里同步判断
        for doc, page, renderer, kind_cn, desc_tpl in (
            (load_profile(slug), "profile.html", render_profile_body, "人物志",
             "从他的自述与实盘记录里还原成长路径、爆仓与翻身的节点、以及他心里那套下注逻辑"),
            (load_system(slug), "system.html", render_system_body, "交易系统",
             "按标的、周期、进出场、仓位、止损逐项拆解他的下单规则，每条结论都可溯源到原推"),
        ):
            if not doc:
                continue
            (out / page).write_text(
                shell(
                    cfg,
                    doc["title"],
                    # description 拼「谁 + 篇幅 + 这篇讲什么」。三项都不能省：
                    # 篇幅传达信息密度，内容说明给出点击理由，缺一项就只剩
                    # 「某某的某文」这种同义反复，在 SERP 里没有任何说服力。
                    f"{arc['author']['name']} 的{kind_cn}，约 {doc['chars']}字，"
                    f"阅读 {doc['minutes']} 分钟。{desc_tpl}。",
                    renderer(arc, doc),
                    depth=1,
                    inline_assets=True,
                    archives=archives,
                    current=slug,
                    seo={
                        "path": f"{slug}/{page}",
                        "jsonld": ld_article(cfg, arc, doc),
                        "og_type": "article",
                        "keywords": (
                            f"{doc['title']},{arc['author']['name']},{kind_cn},"
                            f"交易策略,实盘复盘,{cfg['site']['title']}"
                        ),
                    },
                ),
                encoding="utf-8",
            )
            docs_of.setdefault(slug, []).append(page)
            # 长文进 RSS：按作者最后一条推文日期排序，也就是这篇文章
            # 所用材料的时效 —— 比文件修改时间有意义得多。
            feed_entries.append({
                "title": doc["title"],
                "url": f"{cfg['site']['base_url'].rstrip('/')}/{slug}/{page}",
                "summary": (
                    f"{arc['author']['name']} 的{kind_cn}，约 {doc['chars']} 字，"
                    f"阅读 {doc['minutes']} 分钟。{desc_tpl}。"
                ),
                "author": arc["author"]["name"],
                "date": (arc["stats"].get("last_date") or "")[:10],
                "kind": kind_cn,
            })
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

    # SEO 收尾：sitemap 必须在所有页面写完之后生成，因为它要统计真实产出的页面。
    n_url = write_sitemap(cfg, archives, docs_of)
    write_robots(cfg)
    # IndexNow 密钥文件：放在站点根目录，Bing/Yandex 靠它校验推送来源。
    now_key = write_indexnow_key(cfg)
    # RSS：按日期倒序，全部长文都收（站内一共二十几篇，没必要截断）
    feed_n = write_feed(cfg, sorted(feed_entries, key=lambda e: e["date"], reverse=True))

    sizes = {p.relative_to(BUILD): p.stat().st_size for p in BUILD.rglob("*") if p.is_file()}
    print(f"[build] 输出 {len(archives)} 个作者站 + 总站 → {BUILD}")
    for name, size in sorted(sizes.items(), key=lambda kv: -kv[1])[:6]:
        print(f"  {size / 1024:7.1f} KB  {name}")
    home_kb = (BUILD / "index.html").stat().st_size / 1024
    print(f"[build] 首页 {home_kb:.1f} KB")
    print(f"[seo] sitemap {n_url} 条 URL · robots.txt · canonical/OG/JSON-LD 已注入")
    if now_key:
        print(f"[seo] IndexNow 密钥已产出 {now_key}.txt（Bing/Yandex 推送用）")
    print(f"[seo] RSS feed.xml {feed_n} 篇长文")
    return 0


if __name__ == "__main__":
    sys.exit(main())
