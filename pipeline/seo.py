"""SEO：meta、结构化数据、sitemap、robots。

设计原则：
  - 只在一处生成。title / description / canonical / OG / JSON-LD 全部由
    本模块从 (cfg, 页面类型, 实体) 推导，各渲染入口只传参不拼字符串。
    散在 render_home / render_author / profile 里各写一遍的话，改一次
    站点名就会有三处对不上，搜索引擎会把它们当成不同站点。
  - canonical 用绝对 URL。相对 canonical 在 GitHub Pages 这种子路径
    部署下会被解析成错误地址，等于给自己制造重复内容。
  - 结构化数据用 schema.org 的 WebSite / CollectionPage / ProfilePage /
    Article。这是让搜索结果出现面包屑和知识面板的前提。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import urljoin

from .common import BUILD, load_config


def _abs(cfg: dict, path: str) -> str:
    """把站内相对路径拼成绝对 URL。

    base_url 末尾一定带 `/`（config 里写死了），path 不能以 `/` 开头，
    否则 urljoin 会把子路径整个吃掉 —— 线上是 /trader-archives/，
    拼错就变成 toorq.github.io/index.html，canonical 全指到别处去。
    """
    base = cfg["site"]["base_url"]
    if not base.endswith("/"):
        base += "/"
    return urljoin(base, path.lstrip("/"))


def _clean(text: str, limit: int = 155) -> str:
    """description 收敛到搜索引擎肯显示的区间。

    中文一条搜索结果大约显示 70~78 个字（按 2 字节算约 155 字符），
    超出会被截断成「…」，把关键词截掉就等于白写。这里按字符数
    截到上限，并在断句处收尾，避免半句话被切。
    """
    s = " ".join(str(text).split())
    if len(s) <= limit:
        return s
    cut = s[:limit]
    # 优先在标点处断开，读起来完整
    for mark in ("。", "；", "，", "、", ".", ";", ","):
        pos = cut.rfind(mark)
        if pos > limit * 0.6:
            return cut[: pos + 1]
    return cut.rstrip() + "…"


def _jsonld(data: dict) -> str:
    """JSON-LD 脚本。

    两处都必须处理，少一个就等于整段结构化数据失效：
      1. `@context` 必须存在且是 schema.org —— 缺了它 Google 根本不认这些
         字段名，整段被当作未知 JSON 丢弃。这是最容易漏又最致命的一处。
      2. `</` 必须转义。正文里若出现 `</script>`（作者推文完全可能有，
         他们经常贴代码），会提前闭合脚本标签，把后面的 HTML 当代码执行
         —— 这是真实的 XSS 面。
    """
    payload = {"@context": "https://schema.org", **data}
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return raw.replace("</", "<\\/")


def full_title(cfg: dict, title: str) -> str:
    """给分享卡片用的标题：页面标题 + 站名。

    只在 og:title / twitter:title 用，**不要用回 <title>**。
    两者刻意不同：
      - <title> 出现在搜索结果里，宽度有限，超过 40 字会被 Google 截成
        「…」。作者页标题本身已经 30~40 字，再追加站名必然溢出，
        关键词反而被截掉。
      - og:title 出现在微信/Telegram/Twitter 卡片里，空间宽裕，加上站名
        能强化品牌识别。

    站名不重复追加：首页标题形如「鳄池 CROCPIT｜加密货币交易员推文归档…」，
    站名已在开头。用 endswith 判断会因为站名不在末尾而再追加一次，
    分享卡片上就看得出「X · 鳄池 CROCPIT · 鳄池 CROCPIT」这种重复。
    """
    site_name = cfg["site"]["title"]
    return title if site_name in title else f"{title} · {site_name}"


def head(
    cfg: dict,
    *,
    title: str,
    description: str,
    path: str,
    page_type: str = "website",
    og_type: str = "website",
    jsonld: list[dict] | None = None,
    keywords: str = "",
    published: str = "",
    noindex: bool = False,
) -> str:
    """产出 <head> 里的全部 SEO 标签。shell() 直接把它塞进 head。"""
    site = cfg["site"]
    url = _abs(cfg, path)
    desc = _clean(description)
    # 站名不要把标题撑成「X · 站名 · 站名」：首页的 SEO 标题形如
    # 「鳄池 CROCPIT｜加密货币交易员推文归档…」，站名在开头，
    # 用 endswith 判断会判定「不含站名」而再追加一次，分享卡片上就看得出重复。
    # 改成「标题里只要已经出现站名就不再追加」，对作者页/长文页没有影响
    # （那些标题里本来就没有站名）。
    ftitle = full_title(cfg, title)

    parts = [
        f'<link rel="canonical" href="{url}">',
        # 语言与地区：站点是中文内容、面向中文读者，但作者全是英文圈交易员，
        # 加一条 x-default 指向同一页，避免 Google 把它判成多语言重复页。
        f'<link rel="alternate" hreflang="{site.get("locale", "zh-CN")}" href="{url}">',
        f'<link rel="alternate" hreflang="x-default" href="{url}">',
    ]

    if noindex:
        parts.append('<meta name="robots" content="noindex,follow">')
    else:
        # max-image-preview:large 让缩略图在结果页显示成大图，点击率差别很明显
        parts.append('<meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1">')

    if keywords:
        parts.append(f'<meta name="keywords" content="{keywords}">')

    # Open Graph：微信/Facebook/Telegram 分享卡片全靠它
    og = [
        ("og:type", og_type),
        ("og:site_name", site["title"]),
        ("og:title", ftitle),
        ("og:description", desc),
        ("og:url", url),
        ("og:locale", site.get("locale", "zh-CN").replace("-", "_")),
    ]
    # 分享卡片图。没有 og:image 时卡片退化成纯文字，点击率差一个量级。
    # 尺寸 1200×630 是各平台通用比例；同时给出宽高，让爬虫不必下载就能排版。
    img = _abs(cfg, site.get("og_image", "assets/og-cover.png"))
    og += [
        ("og:image", img),
        ("og:image:width", "1200"),
        ("og:image:height", "630"),
        ("og:image:type", "image/png"),
        ("og:image:alt", f"{site['title']} · {site.get('tagline', '')}"),
    ]
    parts += [f'<meta property="{k}" content="{v}">' for k, v in og]

    # Twitter/X 卡片：这批作者本身都在 X 上，分享到 X 的场景是真实的
    parts += [
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{ftitle}">',
        f'<meta name="twitter:description" content="{desc}">',
        f'<meta name="twitter:url" content="{url}">',
        f'<meta name="twitter:image" content="{img}">',
    ]

    if published:
        parts.append(f'<meta property="article:published_time" content="{published}">')
        parts.append(f'<meta property="article:modified_time" content="{published}">')

    parts.append(f'<meta name="author" content="{site.get("owner", {}).get("name", "")}">')

    for block in jsonld or []:
        parts.append(f'<script type="application/ld+json">{_jsonld(block)}</script>')

    return "\n".join(parts)


# ---------------------------------------------------------------- 结构化数据


def _publisher(cfg: dict) -> dict:
    """站点实体（WebSite）。用于 isPartOf 关系，不直接当 Article 的 publisher。

    schema.org 规定 Article.publisher 只能是 Organization 或 Person，
    塞一个 WebSite 进去是不合规的 —— Google 的富媒体结果校验会直接报
    「publisher 类型无效」，整条 Article 的增强展示资格就没了。
    文章类的 publisher 用下面的 _org()。
    """
    return {
        "@type": "WebSite",
        "@id": _abs(cfg, "index.html") + "#website",
        "name": cfg["site"]["title"],
        "alternateName": cfg["site"].get("tagline", ""),
        "url": _abs(cfg, "index.html"),
        "inLanguage": cfg["site"].get("locale", "zh-CN"),
        "description": _clean(cfg["site"]["description"], 200),
        # WebSite 也可以有 publisher，指向同一个 Organization 实体，
        # 让「站点」和「发布方」在图上连成一个可识别的实体节点。
        "publisher": {"@id": _abs(cfg, "index.html") + "#org"},
    }


def _org(cfg: dict) -> dict:
    """文章的发布方。Organization 才是 Article.publisher 的合法类型。"""
    return {
        "@type": "Organization",
        "@id": _abs(cfg, "index.html") + "#org",
        "name": cfg["site"]["title"],
        "url": _abs(cfg, "index.html"),
        "logo": {
            "@type": "ImageObject",
            "url": _abs(cfg, cfg["site"].get("og_image", "assets/og-cover.png")),
        },
    }


def ld_home(cfg: dict, archives: list[dict]) -> list[dict]:
    """首页：WebSite + SearchAction + 作者清单。

    SearchAction 是让 Google 在结果页直接给出站内搜索框的声明，
    站内有 /search.html?q= 这个入口，符合条件就该申报。
    """
    site = _publisher(cfg)
    site["potentialAction"] = {
        "@type": "SearchAction",
        "target": {
            "@type": "EntryPoint",
            "urlTemplate": _abs(cfg, "search.html") + "?q={search_term_string}",
        },
        "query-input": "required name=search_term_string",
    }
    people = [
        {
            "@type": "Person",
            "name": a["author"]["name"],
            "alternateName": a["author"]["handle"],
            "description": _clean(a["author"].get("focus", ""), 120),
            "url": _abs(cfg, f"{a['author']['slug']}/index.html"),
            # sameAs 把站内的「人」和外部的 X 主页对上号。没有它，
            # 搜索引擎无法确认这页讲的是那个真实存在的账号，
            # 实体识别糊成一团，也就谈不上知识面板或权威性积累。
            "sameAs": [f"https://x.com/{a['author']['handle'].lstrip('@')}"],
        }
        for a in archives
    ]
    listing = {
        "@type": "CollectionPage",
        "@id": _abs(cfg, "index.html") + "#collection",
        "name": f"{cfg['site']['title']} · 在册巨鳄",
        "isPartOf": {"@id": site["@id"]},
        "about": people,
    }
    # Organization 必须与 site 同页出现：site.publisher 用 @id 引用它，
    # 被引用的节点不在同一页就是悬空引用，Google 的校验会直接忽略这条关系。
    return [site, _org(cfg), listing]


def ld_author(cfg: dict, arc: dict) -> list[dict]:
    """作者页：ProfilePage + Person + 面包屑。

    面包屑是搜索结果里显示「鳄池 › 熬鹰资本」那种层级路径的来源，
    比裸标题的点击率高不少。
    """
    a, st = arc["author"], arc["stats"]
    site = _publisher(cfg)
    url = _abs(cfg, f"{a['slug']}/index.html")
    person = {
        "@type": "Person",
        "name": a["name"],
        "alternateName": a["handle"],
        "description": _clean(a.get("focus", "")),
        "url": url,
        "jobTitle": "交易员",
        "sameAs": [f"https://x.com/{a['handle'].lstrip('@')}"],
    }
    page = {
        "@type": "ProfilePage",
        "@id": url + "#page",
        "url": url,
        "name": f"{a['name']} {a['handle']} · 推文归档",
        "isPartOf": {"@id": site["@id"]},
        "mainEntity": person,
        "dateModified": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "description": f"{a['name']} 的 {st['total']} 条公开推文归档，{st['s']} 条 S 级精选。",
    }
    crumbs = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": cfg["site"]["title"], "item": _abs(cfg, "index.html")},
            {"@type": "ListItem", "position": 2, "name": a["name"], "item": url},
        ],
    }
    return [page, person, crumbs]


def ld_article(cfg: dict, arc: dict, doc: dict) -> list[dict]:
    """人物志 / 交易系统长文：Article + 面包屑。

    这两份是有实质篇幅的原创长文（万字级），是最该被索引的页面。

    datePublished / dateModified / image 三个字段缺一不可：
      - 没有日期，Google 无法判断内容时效，也不给「文章」富媒体展示
      - 没有 image，无法进入图文并排的展示位
      - publisher 类型写错（WebSite 而非 Organization）会被判定无效，
        连带整条 Article 的增强资格作废
    日期取作者最后一条推文的日期 —— 这是文章所用材料的真实时效，
    比构建时间有意义（用构建时间等于每次重建都谎报「刚刚更新」）。
    """
    a = arc["author"]
    url = _abs(cfg, f"{a['slug']}/{doc['page']}")
    site = _publisher(cfg)
    published = (arc["stats"].get("last_date") or "")[:10]
    img = _abs(cfg, cfg["site"].get("og_image", "assets/og-cover.png"))
    art = {
        "@type": "Article",
        "headline": _clean(doc["title"], 110),
        "url": url,
        "mainEntityOfPage": {"@type": "WebPage", "@id": url},
        "author": {"@type": "Person", "name": cfg["site"].get("owner", {}).get("name", "")},
        # about 指向被写的交易员本人，让搜索引擎把文章和人对上号
        "about": {
            "@type": "Person",
            "name": a["name"],
            "alternateName": a["handle"],
            "url": _abs(cfg, f"{a['slug']}/index.html"),
        },
        "publisher": _org(cfg),
        "isPartOf": {"@id": site["@id"]},
        "inLanguage": cfg["site"].get("locale", "zh-CN"),
        "wordCount": int(doc["chars"]) if str(doc["chars"]).isdigit() else None,
        "description": _clean(f"{a['name']} 的{doc['kind']}：{doc['title']}"),
        "image": {"@type": "ImageObject", "url": img, "width": 1200, "height": 630},
        "datePublished": published or None,
        "dateModified": published or None,
    }
    art = {k: v for k, v in art.items() if v is not None}
    crumbs = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": cfg["site"]["title"], "item": _abs(cfg, "index.html")},
            {"@type": "ListItem", "position": 2, "name": a["name"], "item": _abs(cfg, f"{a['slug']}/index.html")},
            {"@type": "ListItem", "position": 3, "name": doc["title"], "item": url},
        ],
    }
    return [art, crumbs]


def ld_search(cfg: dict) -> list[dict]:
    site = _publisher(cfg)
    return [
        site,
        {
            "@type": "SearchResultsPage",
            "name": "跨作者检索",
            "isPartOf": {"@id": site["@id"]},
            "url": _abs(cfg, "search.html"),
        },
    ]


# ---------------------------------------------------------------- sitemap & robots


def write_sitemap(cfg: dict, archives: list[dict], docs: dict[str, list[str]]) -> int:
    """产出 sitemap.xml。

    docs 形如 {slug: ["profile.html", "system.html"]}，只放真实存在的页面 ——
    sitemap 里列 404 会被 Search Console 记成错误，多了会降低整站的抓取信任度。

    lastmod 用作者最后一条推文的日期：这是页面内容真正变化的时间点。
    用构建时间当 lastmod 是常见的错误做法，每次重建都会谎报「全部更新」，
    Google 会逐渐忽略这个字段。
    优先级只作为提示，不写 change 频率（静态归档没有固定更新节奏）。
    """
    urls: list[tuple[str, str, str]] = []  # (loc, lastmod, priority)

    last_of = {}
    for arc in archives:
        ld = (arc["stats"].get("last_date") or "")[:10]
        last_of[arc["author"]["slug"]] = ld

    overall = max([v for v in last_of.values() if v], default="")

    urls.append((_abs(cfg, "index.html"), overall, "1.0"))
    # 检索页刻意不进 sitemap：它自身标了 noindex（结果页是被参数组合命中的
    # 薄页面，索引它只会稀释站内权重）。把 noindex 的页面提交进 sitemap，
    # Search Console 会报「Submitted URL marked noindex」，是自相矛盾的配置。
    for arc in archives:
        slug = arc["author"]["slug"]
        lm = last_of.get(slug) or overall
        urls.append((_abs(cfg, f"{slug}/index.html"), lm, "0.9"))
        for page in docs.get(slug, []):
            urls.append((_abs(cfg, f"{slug}/{page}"), lm, "0.8"))

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for loc, lm, pri in urls:
        lines.append("<url>")
        lines.append(f"<loc>{loc}</loc>")
        if lm:
            lines.append(f"<lastmod>{lm}</lastmod>")
        lines.append(f"<priority>{pri}</priority>")
        lines.append("</url>")
    lines.append("</urlset>")
    (BUILD / "sitemap.xml").write_text("\n".join(lines), encoding="utf-8")
    return len(urls)


def write_robots(cfg: dict) -> None:
    """robots.txt。

    AI 抓取：显式允许 GPTBot / ClaudeBot / PerplexityBot 等。
    这个站的价值就是语料被引用，主动开放比被动等待更划算；
    同时留一条 Disallow 给 /data 之类没有索引价值的原始 JSON。
    """
    base = cfg["site"]["base_url"]
    if not base.endswith("/"):
        base += "/"
    txt = f"""# {cfg['site']['title']}
# 内容为公开推文的整理归档，欢迎搜索引擎与 AI 检索引用。

User-agent: *
Allow: /
# 数据湖与索引文件没有独立检索价值，抓了只是浪费对方配额
Disallow: /search-index.json
Disallow: /*/search-text.json
Disallow: /*/list-index.json
Disallow: /*/*_tweets.csv
Disallow: /*/*_featured.csv
Disallow: /*/*_mental_models.csv

# AI 检索器：明确放行（默认已 Allow，这里写明是为了表达意图）
User-agent: GPTBot
Allow: /

User-agent: ClaudeBot
Allow: /

User-agent: PerplexityBot
Allow: /

User-agent: Google-Extended
Allow: /

Sitemap: {base}sitemap.xml
"""
    (BUILD / "robots.txt").write_text(txt, encoding="utf-8")


def write_indexnow_key(cfg: dict) -> str | None:
    """产出 IndexNow 校验用的密钥文件。

    IndexNow 是 Bing / Yandex / Seznam / Naver 共用的主动推送协议：在站点根目录
    放一个 `<key>.txt`（内容是 key 本身），然后 POST 一批 URL 到
    api.indexnow.org，对方几分钟内就会来抓，不必等自然爬取排期。

    为什么值得做：这个站上线后长时间零收录 —— sitemap 只是「告诉对方有这么
    些页面」，不等于「请现在来抓」。sitemap 发现是排期行为，新站可能要等两周
    到两个月；IndexNow 是即时通道。

    key 从 config 的 site.indexnow_key 读，没配就不产出（不在仓库里硬编码密钥，
    否则任何人拿到都能往你的索引里推任意 URL）。
    Google 目前不支持 IndexNow，仍需 Search Console 提交 sitemap，这一点不能混淆。
    """
    key = (cfg["site"].get("indexnow_key") or "").strip()
    if not key:
        return None
    (BUILD / f"{key}.txt").write_text(key, encoding="utf-8")
    return key


def indexnow_payload(cfg: dict, urls: list[str]) -> dict:
    """构造 IndexNow 请求体。keyLocation 必须与根目录密钥文件地址完全一致。"""
    base = cfg["site"]["base_url"]
    if not base.endswith("/"):
        base += "/"
    key = cfg["site"]["indexnow_key"]
    return {
        "host": base.split("//", 1)[1].split("/", 1)[0],
        "key": key,
        "keyLocation": f"{base}{key}.txt",
        "urlList": urls,
    }


# ---------------------------------------------------------------- RSS 订阅源


def write_feed(cfg: dict, entries: list[dict]) -> int:
    """产出 feed.xml（RSS 2.0）。

    为什么值得做：RSS 是「自动发现」的标准通道。搜索引擎和各类聚合器
    （Feedly、Inoreader、Telegram 机器人、不少 AI 抓取管道）都会定期拉
    订阅源，站点一有更新就被动地被人发现 —— 不需要读者恰好搜到关键词。
    对全文归档站来说，这是 sitemap 之外的第二条发现路径，且按时间排序。

    entries 由 build 传入，每条形如：
        {"title", "url", "summary", "author", "date"(YYYY-MM-DD), "kind"}

    用 RSS 2.0 而不是 Atom：兼容面更宽，各类聚合器都吃得下。
    guid 用页面绝对 URL 且 isPermaLink="true"，避免聚合器把同一篇当成两条。
    """
    from xml.sax.saxutils import escape as xesc

    site = cfg["site"]
    base = site["base_url"]
    if not base.endswith("/"):
        base += "/"
    home = _abs(cfg, "index.html")

    # pubDate 必须是 RFC 822 格式，写 ISO 会被一部分聚合器当成无效日期整条丢弃
    def rfc822(d: str) -> str:
        try:
            dt = datetime.strptime(d[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            dt = datetime.now(timezone.utc)
        return dt.strftime("%a, %d %b %Y %H:%M:%S +0000")

    latest = max((e["date"] for e in entries if e.get("date")), default="")
    build_date = rfc822(latest) if latest else rfc822(datetime.now(timezone.utc).strftime("%Y-%m-%d"))

    items = []
    for e in entries:
        items.append(
            "<item>"
            f"<title>{xesc(e['title'])}</title>"
            f"<link>{xesc(e['url'])}</link>"
            f'<guid isPermaLink="true">{xesc(e['url'])}</guid>'
            f"<pubDate>{rfc822(e.get('date', ''))}</pubDate>"
            f"<category>{xesc(e.get('kind', '长文'))}</category>"
            f"<author>{xesc(e.get('author', ''))}</author>"
            f"<description>{xesc(e.get('summary', ''))}</description>"
            "</item>"
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "<channel>\n"
        f"<title>{xesc(site['title'])}</title>\n"
        f"<link>{xesc(home)}</link>\n"
        f"<description>{xesc(site.get('description', ''))}</description>\n"
        f"<language>{site.get('locale', 'zh-CN')}</language>\n"
        f"<lastBuildDate>{build_date}</lastBuildDate>\n"
        f'<atom:link href="{xesc(base)}feed.xml" rel="self" type="application/rss+xml"/>\n'
        + "\n".join(items)
        + "\n</channel>\n</rss>\n"
    )
    (BUILD / "feed.xml").write_text(xml, encoding="utf-8")
    return len(entries)
