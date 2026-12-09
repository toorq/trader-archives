"""分析层：去重 → 语义分区 → S/A/B 分级 → 核心观点抽取 → RAG 索引。

默认走零成本规则打标（加权关键词命中）。若要接 LLM 打标，只需实现
`llm_tagger(text, sections) -> section_key` 并设 config.analyze.tagger = "llm"。
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections import Counter, defaultdict

from .common import (
    DATA,
    excerpt,
    load_config,
    normalize_key,
    read_json,
    safe_slug,
    tags_in,
    write_csv,
    write_json,
)

MISC_SECTION = {
    "key": "misc",
    "label": "随笔与杂项",
    "desc": "未能归入固定板块的碎片记录",
    "keywords": [],
}

# 观点句的高信号标记：这些短语出现，说明作者在给判断而不是在描述事实
OPINION_MARKERS = (
    "我认为", "我觉得", "核心是", "本质", "关键是", "重点是", "必须", "永远不要",
    "千万不要", "别去", "最重要", "唯一的", "一定是", "不要", "记住", "结论",
    "说白了", "换句话说", "真正的", "只有", "一定不能", "铁律", "原则",
)

# 英文观点标记。缺了这一段时，纯英文语料只能靠「句子里有数字」这一条
# 通过筛选，结果抽出来的全是 "how tf is crypto dead" / "so $CRCL is 10x"
# 这类随口反问——它们带数字，但不是可复用的判断。英文推文在 X 上占大头，
# 这个缺口会影响所有英文作者，不只是某一个人。
#
# 注意这一组只放**强判断**句式。早期版本把 "must " / "should " / "need to " /
# "the real " 也当标记，结果疑问句照样通过（"what should we do more/less of?"），
# 抽出来 24 条里一大半是问句。这几个词在英文里既是判断词也是提问词，不能靠它
# 区分陈述和发问，判断是否为问句必须交给 _RE_QUESTION_LEAD 与句末问号去做。
OPINION_MARKERS_EN = (
    # 第一人称判断：作者在表明自己的立场
    "i think", "i believe", "i'd argue", "i would argue", "in my view",
    "i've found", "ive found", "i have found", "i pay", "i started", "i want",
    "i have a thesis", "i don't think", "i do not think", "i'm convinced",
    # 断言式定性
    "the key is", "the point is", "the truth is", "the biggest", "the strongest",
    "the hardest", "the problem with", "the issue with", "the difference between",
    "is a massive", "is the most", "is an underrated", "are the ones",
    "tend to", "ends up", "always end up", "the only", "only way", "only thing",
    # 方法论词汇
    "thesis", "framework", "principle", "discipline", "edge in",
    "hardest part", "most important", "my rule", "position sizing",
    "risk management", "mental model", "conviction",
    # 经验总结句式
    "here's why", "here is why", "reason being", "which is why",
    "the mistake", "wrong about", "lesson", "learned",
    "don't ", "do not ", "avoid ", "never ",
)

# 疑问句开头词。这些词开头的句子即便含判断词也在发问，不是可复用的结论。
_RE_QUESTION_LEAD = re.compile(
    r"^\s*(?:who|what|when|where|why|how|which|whose|whom|"
    r"is|are|was|were|do|does|did|can|could|would|should|shall|may|might|will|"
    r"am|has|have|had|isn't|aren't|don't|doesn't|didn't|can't|won't|"
    r"any(?:one|body)|any think)\b",
    re.I,
)
# 英文句末若停在这些词上，说明是从句子中间切出来的残句
_RE_EN_DANGLING = re.compile(
    r"\b(?:the|a|an|and|or|but|of|to|with|for|if|is|are|was|were|that|which|"
    r"because|so|as|at|in|on|by|from|than|then|when|while|like|about|"
    r"this|these|those|my|your|his|her|its|our|their)\W*$",
    re.I,
)
# 营销/活动/播客预告：不是认知，是推广文案
_RE_PROMO = re.compile(
    r"just joined|pocketed|airdrop|whitelist|giveaway|"
    r"won the .{0,40}(?:comp|competition|tournament|invitational)|"
    r"ep\.?\s*\d|episode\s*\d|live!|livestream|"
    r"@\w+\s+live|^\s*\d{1,2}:\d{2}\s*-|"
    r"link in bio|dm me|join (?:us|now)|sign up|referral|"
    r"congrats|gm\b|gn\b",
    re.I,
)

_ALL_MARKERS = OPINION_MARKERS + OPINION_MARKERS_EN


def _marker_hits(text: str) -> int:
    """统计观点标记命中数。英文标记按小写比对，避免句首大写漏掉。"""
    low = text.lower()
    return sum(1 for m in OPINION_MARKERS if m in text) + sum(
        1 for m in OPINION_MARKERS_EN if m in low
    )

_RE_NUM = re.compile(r"\d+(?:\.\d+)?%?")
_RE_SENT = re.compile(r"[^。！？!?\n]+[。！？!?]?")
_RE_EMOJI = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\u2B00-\u2BFF]+"
)
# 列表序号开头（"3." "1、" "①"）—— 说明这句是从清单里切出来的，脱离上下文没意义
_RE_LIST_LEAD = re.compile(r"^\s*(?:\d{1,2}\s*[.、)）]|[①②③④⑤⑥⑦⑧⑨⑩]|[-•·*]\s)")
# 以连接词/转折词开头 —— 上一句的续写，不是独立观点
_RE_CONT_LEAD = re.compile(r"^\s*(?:但是|但|所以|因为|而且|并且|然后|还有|另外|不过|其实|就是|这样|那么|如果|虽然|于是|因此|总之)")
# 单个孤立的阿拉伯数字（价格/数量），说明这句在讲某次具体操作而非可复用的认知
_RE_PRICE = re.compile(r"^\s*\D{0,6}\d+(?:\.\d+)?\s")
# 即时判断词：这类句子今天有效、下周就过期，不该当成「核心观点」长期展示
_RE_TIMELY = re.compile(r"昨天|今天|今日|明天|本周|这周|上周|刚才|刚刚|现在这种|这轮|今晚|昨晚|前面周末|这波|本轮|本周内")
# 情绪化口语/脏话：能说明性格，但不适合当「认知模型」摆在首页
_RE_PROFANE = re.compile(r"妈的|牛逼|装逼|有病|傻[逼比b]|操蛋|卧槽|我操|坑爹")
# 单次盈亏复盘（"亏回去 500 万"）：事后叙述，不是可复用原则
_RE_PNL_EVENT = re.compile(r"亏回去|赚了\s*\d|心在滴血|一单赚")
# 具体标的代码 + 当下持仓/市值数据：三个月后就看不懂了
_RE_TICKER_NOW = re.compile(r"[A-Z]{2,8}\s*持仓|持仓量\s*\d|市值只有|目前\s*\d|现在\s*\d+\s*[万亿]")
# 个人经历流水：学历、家庭、打工年限之类，与交易认知无关
_RE_BIO = re.compile(r"本科|高考|语文|数学|英语|物理|化学|地下室|上下铺|客服|产品经理|大二|初中|高中")
# 「记录类」板块：内容是流水账与日常，不该产出抽象观点
_RECORD_SECTION = re.compile(r"实盘记录|日常|日志|打卡|流水")


def _build_keyword_index(sections: list[dict]) -> list[tuple[str, str, float]]:
    """(keyword_lower, section_key, weight)。词越长越具体，权重越高。"""
    index: list[tuple[str, str, float]] = []
    for sec in sections:
        for kw in sec.get("keywords", []):
            weight = 1.0 + min(len(kw), 8) * 0.35
            index.append((kw.lower(), sec["key"], weight))
    index.sort(key=lambda item: len(item[0]), reverse=True)
    return index


def classify(text: str, index, sections: list[dict]) -> tuple[str, dict[str, float]]:
    lowered = text.lower()
    scores: dict[str, float] = defaultdict(float)
    for kw, key, weight in index:
        hits = lowered.count(kw)
        if hits:
            # 同一关键词重复出现收益递减，避免刷词
            scores[key] += weight * (1 + math.log(hits, 2))
    if not scores:
        return MISC_SECTION["key"], {}
    best = max(scores.items(), key=lambda kv: kv[1])[0]
    return best, dict(scores)


def engagement_raw(rec: dict, weights: dict) -> float:
    return (
        rec["likes"] * weights.get("likes", 1.0)
        + rec["retweets"] * weights.get("retweets", 3.0)
        + rec["replies"] * weights.get("replies", 2.0)
        + rec["quotes"] * weights.get("quotes", 2.5)
    )


def percentile_ranks(values: list[float]) -> list[float]:
    """把互动量换算成 0~1 的作者内分位。绝对值饱和问题在这里被绕开。"""
    n = len(values)
    if n <= 1:
        return [1.0] * n
    order = sorted(range(n), key=lambda i: values[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg_rank = (i + j) / 2
        for k in range(i, j + 1):
            ranks[order[k]] = avg_rank / (n - 1)
        i = j + 1
    return ranks


def score_record(rec: dict, cfg: dict, eng_score: float, kw_total: float) -> float:
    g = cfg["grading"]
    w = g["weights"]

    text = rec["text"]
    length = len(text)
    len_score = min(length / 420, 1.0)
    structure = 0.0
    if "\n" in text:
        structure += 0.18
    if _RE_NUM.search(text):
        structure += 0.14
    if text.count("\n") >= 2:
        structure += 0.10
    if any(m in text for m in _ALL_MARKERS):
        structure += 0.22
    sub_score = min(len_score * 0.6 + structure, 1.0)

    focus_score = min(kw_total / 6.0, 1.0) if kw_total else 0.0

    total = (
        eng_score * w["engagement"]
        + sub_score * w["substance"]
        + focus_score * w["focus"]
    )
    return round(total, 2)


def grade_of(score: float, text: str, cfg: dict) -> str:
    g = cfg["grading"]
    if score >= g["s_threshold"] and len(text) >= g["min_chars_for_s"]:
        return "S"
    if score >= g["a_threshold"]:
        return "A"
    return "B"


def split_sentences(text: str) -> list[str]:
    parts = [s.strip() for s in _RE_SENT.findall(text)]
    return [s for s in parts if len(s) >= 12]


def _is_complete_statement(clean: str) -> bool:
    """判断切出来的片段是不是一个完整的陈述句。

    这里放宽了原来「句末必须有标点」的要求。英文推文的段落普遍不用句号：
    一段 120 字符的话经常一路写到底，靠换行分隔。原规则只认 `。！？!?` 结尾，
    结果是英文陈述句被整批丢掉，能通过的只有以 `?` 收尾的反问句——
    这正是抽出 24 条里大半是问句的直接原因。

    改为三选一：以句末标点收尾、或以冒号结束的小标题、或是没被切断的完整行
    （结尾不是 the/and/to 这类悬空虚词）。
    """
    if clean.endswith(("。", "！", "？", "!", "?")):
        return True
    # 无句号但结尾不是悬空虚词 → 当成完整陈述
    return not _RE_EN_DANGLING.search(clean)


def extract_models(records: list[dict], limit: int = 24, per_section: int = 4) -> list[dict]:
    """抽取高信号观点句，作为「核心原话模型」。

    纯按分数取 Top-N 会被某一两个板块垄断（实测 2861 条推文里，
    Top12 全部来自同两个板块）。改为先在每个板块内取前 per_section 条，
    再按分数补足到 limit，保证各板块都有代表观点。
    """
    # 板块 key → 显示名，用于识别「记录类」板块
    sec_label = {r["section"]: r.get("sec_label", "") for r in records}
    counter: Counter = Counter()
    pool: dict[str, dict] = {}
    grade_weight = {"S": 3.0, "A": 2.0, "B": 1.0}
    for rec in records:
        weight = grade_weight.get(rec["grade"], 1.0)
        for sent in split_sentences(rec["text"]):
            clean = _RE_EMOJI.sub("", sent).strip()
            # 冒号/逗号结尾的是残句（原文是列表引导语），不算完整观点
            if clean.endswith(("：", ":", "，", ",", "、", "…")):
                continue
            # 清单片段与续写句不是独立观点
            if _RE_LIST_LEAD.match(clean) or _RE_CONT_LEAD.match(clean):
                continue
            # 以价格/数量开头的多半是某次具体操作复盘，不是可复用认知
            if _RE_PRICE.match(clean):
                continue
            if len(clean) < 16 or len(clean) > 200:
                continue
            # 完整陈述句判定（英文长推文段落常无句号，见 _is_complete_statement）
            if not _is_complete_statement(clean):
                continue
            # 疑问句一律不算「认知模型」。
            # 原规则只要求句末有问号，结果 "what should we do more/less of?"、
            # "who else should we invite?" 这类提问被当成观点收进来。判断一个作者
            # 的方法论，不能用他自己在问的问题——那是他和读者互动，不是他的结论。
            if clean.rstrip().endswith(("?", "？")):
                continue
            if _RE_QUESTION_LEAD.match(clean):
                continue
            # 营销/活动/播客预告不是认知
            if _RE_PROMO.search(clean):
                continue
            hit = _marker_hits(clean)
            # 有判断标记，或者是带数字的论断句，都算候选
            if not hit and not (_RE_NUM.search(clean) and len(clean) >= 20):
                continue
            # 带时效词的即时判断、个人经历流水、脏话、单次盈亏复盘，都不是可复用的认知
            if (
                _RE_TIMELY.search(clean)
                or _RE_BIO.search(clean)
                or _RE_PROFANE.search(clean)
                or _RE_PNL_EVENT.search(clean)
                or _RE_TICKER_NOW.search(clean)
            ):
                continue
            key = normalize_key(clean)
            counter[key] += weight * (1 + 0.5 * hit)
            prev = pool.get(key)
            if prev is None or len(clean) > len(prev["text"]):
                pool[key] = {
                    "text": clean,
                    "tweet_id": rec["id"],
                    "section": rec["section"],
                    "section_label": sec_label.get(rec["section"], ""),
                }

    def score(m: dict) -> float:
        return counter[normalize_key(m["text"])]

    # 1) 板块内取头部，保证覆盖面。
    #    「记录类」板块（实盘流水、日常打卡）天然不产抽象认知，不占配额，
    #    否则会把高考分数、租房价格这类句子当成观点展示出来。
    by_section: dict[str, list[dict]] = {}
    for m in pool.values():
        if _RECORD_SECTION.search(m.get("section_label", "")):
            continue
        by_section.setdefault(m["section"], []).append(m)
    picked: list[dict] = []
    for sec_key, rows in by_section.items():
        # misc 是兜底板块，条目最多但都是归不进固定类目的碎片（这个作者占 62%）。
        # 给它和其他板块一样的配额，等于让碎片挤掉真正的框架性内容。
        quota = min(per_section, 2) if sec_key == MISC_SECTION["key"] else per_section
        picked.extend(sorted(rows, key=lambda m: (score(m), len(m["text"])), reverse=True)[:quota])

    # 2) 剩余名额从全局高分里补，去重后按分数排序
    chosen = {normalize_key(m["text"]) for m in picked}
    rest = sorted(
        (
            m
            for m in pool.values()
            if normalize_key(m["text"]) not in chosen
            and not _RECORD_SECTION.search(m.get("section_label", ""))
        ),
        key=lambda m: (score(m), len(m["text"])),
        reverse=True,
    )
    picked.extend(rest[: max(0, limit - len(picked))])
    picked.sort(key=lambda m: (score(m), len(m["text"])), reverse=True)
    # 收敛上限：模型数不该逼近语料总量。
    # limit=24 是为高产作者设的固定值，遇到低频作者就会失控——
    # 实测 Jason60704294 只有 29 条合格语料，却抽出 24 个「核心观点」，
    # 等于把整份归档摊开当精选，页面失去筛选意义。改成最多取语料的三分之一。
    cap = max(6, min(limit, len(records) // 3))
    return picked[:cap]


def build_rag_index(records: list[dict], meta: dict) -> dict:
    """浏览器端混合检索用的轻量索引：不建向量库，只存切片 + 归一化文本。"""
    docs = []
    for rec in records:
        docs.append(
            {
                "i": rec["id"],
                "s": rec["section"],
                "g": rec["grade"],
                "d": rec["created_at"][:10],
                "t": rec["text"],
                "n": normalize_key(rec["text"])[:400],
                "u": rec["url"],
            }
        )
    return {"version": 1, "author": meta, "doc_count": len(docs), "docs": docs}


def _url_owner(url: str) -> str:
    """从推文 URL 里取作者 handle；`/i/status/<id>` 这种简写返回空串。

    `i` 是 X 的内部路由，会 307 到真实作者，所以看到它不能判为「别人的推文」。
    """
    m = re.search(r"x\.com/([^/]+)/status/", url or "")
    if not m:
        return ""
    owner = m.group(1)
    return "" if owner.lower() == "i" else owner


def canon_url(url: str, handle: str) -> str:
    """把 `/i/status/<id>` 补成 `/<handle>/status/<id>`。

    搜索时间线返回的是简写 URL。简写虽然能跳转，但读者点开前看不到
    是谁的推文，用在「溯源」场景里会让人怀疑归属。补齐后一目了然。
    """
    if "/i/status/" in (url or ""):
        return re.sub(r"/i/status/", f"/{handle.lstrip('@')}/status/", url)
    return url or ""


def analyze_author(author: dict, cfg: dict, index, sections: list[dict]) -> dict:
    slug = safe_slug(author["slug"])
    raw = read_json(DATA / slug / "raw.json", []) or []

    # 0) 归属过滤：只保留作者本人的推文。
    #    X 的引用推文（quote）在 API 里既不是 retweet 也没有 "RT @" 前缀，
    #    is_retweet 会是 false，肉眼也看不出来——所以只能靠 URL 上的作者名判断。
    #    这一步必须在打分之前做，否则别人的高互动推文会挤进核心观点。
    handle = author["handle"].lstrip("@")
    total_raw = len(raw)
    foreign = 0
    kept: list[dict] = []
    for rec in raw:
        owner = _url_owner(rec.get("url", ""))
        if owner and owner.lower() != handle.lower():
            foreign += 1
            continue
        rec["url"] = canon_url(rec.get("url", ""), handle)
        kept.append(rec)
    raw = kept

    # 1) 去重：同文本归一化后只留互动最高的一条
    seen: dict[str, dict] = {}
    dropped = 0
    for rec in raw:
        if rec.get("is_retweet"):
            dropped += 1
            continue
        key = normalize_key(rec["text"])
        if not key:
            continue
        prev = seen.get(key)
        if prev is None:
            seen[key] = rec
        else:
            dropped += 1
            if engagement_raw(rec, cfg["grading"]["engagement_weights"]) > engagement_raw(
                prev, cfg["grading"]["engagement_weights"]
            ):
                seen[key] = rec
    records = list(seen.values())

    # 2) 分类 + 打分
    # 上游若自带分类（开源数据集通常有），优先采用；否则回落到关键词匹配。
    upstream_used = 0
    upstream_sections: dict[str, dict] = {}
    for rec in records:
        up = rec.get("upstream") or {}
        if up.get("domainName"):
            rec["section"] = "up:" + (up.get("domainId") or normalize_key(up["domainName"]))
            rec["section_scores"] = {}
            rec["artifacts"] = {}
            # 动态登记上游板块
            key = rec["section"]
            if key not in upstream_sections:
                upstream_sections[key] = {
                    "key": key,
                    "label": up["domainName"],
                    "desc": "",
                    "keywords": [],
                }
            # 透传话题、角色、原分级等层级信息
            for field in ("topicTitle", "roleLabel", "qualityTier", "qualityScore",
                          "volumeName", "shortNote"):
                if up.get(field) not in (None, ""):
                    rec[field[0].lower() + field[1:] if field != "topicTitle" else "topic"] = up[field]
            upstream_used += 1
        else:
            section_key, scores = classify(rec["text"], index, sections)
            rec["section"] = section_key
            rec["section_scores"] = scores
        rec["tags"] = tags_in(rec["text"])
        rec["excerpt"] = excerpt(rec["text"], 100)
        rec["chars"] = len(rec["text"])

    # 板块显示名回填到每条记录：抽观点时要用它判断这是不是「记录类」板块
    label_of = {s["key"]: s["label"] for s in sections}
    # misc 是兜底板块，不在 config.sections 里，之前漏登记导致它的 sec_label 是空串，
    # 页面和「记录类板块」判断都拿不到显示名。
    label_of.setdefault(MISC_SECTION["key"], MISC_SECTION["label"])
    label_of.update({k: v["label"] for k, v in upstream_sections.items()})
    for rec in records:
        rec["sec_label"] = label_of.get(rec["section"], "")

    # 上游板块并入板块表（排关键词板块之后，避免覆盖自定义板块）
    if upstream_used:
        sections = sections + [upstream_sections[k] for k in
                               sorted(upstream_sections, key=lambda x: -sum(
                                   1 for r in records if r["section"] == x))]

    # 互动分位按作者自身语料校准，避免高人气账号整体虚高
    eng_raw = [engagement_raw(r, cfg["grading"]["engagement_weights"]) for r in records]
    for rec, eng_score in zip(records, percentile_ranks(eng_raw)):
        rec["eng_pct"] = round(eng_score, 4)
        kw_total = sum(rec["section_scores"].values())
        rec["score"] = score_record(rec, cfg, eng_score, kw_total)
        # 上游若已给出分级，直接采用（数据源本身做过人工/语义精分，优于启发式）
        up_tier = (rec.get("upstream") or {}).get("qualityTier")
        rec["grade"] = up_tier if up_tier in ("S", "A", "B", "C") else grade_of(rec["score"], rec["text"], cfg)

    # 分级配额：S 最多 15%、A 最多 35%，超出部分降级，保证 S 是真的稀
    # （上游自带分级时跳过，尊重原数据的分层）
    if not upstream_used:
        for cap_key, cap_ratio, fallback in (("S", 0.15, "A"), ("A", 0.35, "B")):
            pool = [r for r in records if r["grade"] == cap_key]
            allowed = max(1, int(len(records) * cap_ratio)) if records else 0
            if len(pool) > allowed:
                pool.sort(key=lambda r: r["score"], reverse=True)
                for rec in pool[allowed:]:
                    rec["grade"] = fallback

    # 排序策略按样本量分两档：
    #   大样本（≥200 条）按 S→A→分数，让精选内容集中在前面，这是首屏该有的样子；
    #   小样本（<200 条）按时间倒序，因为条数本来就少，「最新说了什么」比
    #   「哪条分数高」更有信息量，否则 19 条里 14 条 S 会让时间线完全乱掉。
    if len(records) >= 200:
        records.sort(key=lambda r: (r["grade"] != "S", r["grade"] != "A", -r["score"]))
    else:
        # 同一天内保持输入文件里的原始顺序（时间只到分钟时排序键会打平，
        # 不加稳定次序就会在同日记录之间随机跳动）
        for _i, _r in enumerate(records):
            _r["_src"] = _i
        records.sort(key=lambda r: (r["created_at"], -r["_src"]), reverse=True)
    by_section: dict[str, list[dict]] = defaultdict(list)
    for rec in records:
        by_section[rec["section"]].append(rec)

    models = extract_models(records)
    for idx, model in enumerate(models, 1):
        model["ref"] = f"M{idx:02d}"

    stats = {
        "total": len(records),
        "dropped": dropped,
        "foreign": foreign,
        "raw_total": total_raw,
        "s": sum(1 for r in records if r["grade"] == "S"),
        "a": sum(1 for r in records if r["grade"] == "A"),
        "b": sum(1 for r in records if r["grade"] == "B"),
        "chars": sum(r["chars"] for r in records),
        "models": len(models),
        "by_section": {k: len(v) for k, v in by_section.items()},
        "first_date": min((r["created_at"] for r in records if r["created_at"]), default=""),
        "last_date": max((r["created_at"] for r in records if r["created_at"]), default=""),
    }

    out = {
        "author": {
            "slug": slug,
            "name": author["name"],
            "handle": author["handle"],
            "focus": author.get("focus", ""),
        },
        "stats": stats,
        "records": records,
        "models": models,
        "sections": [
            {
                "key": sec["key"],
                "label": sec["label"],
                "desc": sec["desc"],
                "count": len(by_section.get(sec["key"], [])),
            }
            for sec in sections + [MISC_SECTION]
            if by_section.get(sec["key"])
        ],
    }

    write_json(DATA / slug / "archive.json", out)
    write_json(DATA / slug / "ai_rag_index.json", build_rag_index(records, out["author"]))
    write_csv(
        DATA / slug / f"{slug}_tweets.csv",
        records,
        ["id", "created_at", "grade", "score", "section", "chars", "likes", "retweets", "replies",
         "quotes", "excerpt", "text", "url", "tags"],
    )
    write_csv(
        DATA / slug / f"{slug}_featured.csv",
        [r for r in records if r["grade"] in ("S", "A")],
        ["id", "created_at", "grade", "score", "section", "likes", "excerpt", "text", "url"],
    )
    write_csv(
        DATA / slug / f"{slug}_mental_models.csv",
        models,
        ["ref", "section", "text", "tweet_id"],
    )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="分类、分级并生成索引")
    parser.add_argument("--author", default=None)
    args = parser.parse_args(argv)

    cfg = load_config()
    sections = cfg["sections"]
    index = _build_keyword_index(sections)

    authors = cfg["authors"]
    if args.author:
        authors = [a for a in authors if a["slug"] == args.author]

    print(f"[analyze] 板块 {len(sections)} 个 · 关键词 {len(index)} 条")
    summary = []
    for author in authors:
        out = analyze_author(author, cfg, index, sections)
        st = out["stats"]
        summary.append({"slug": st, "author": out["author"]})
        print(
            f"· {out['author']['name']}: {st['total']} 条 "
            f"(S {st['s']} / A {st['a']} / B {st['b']}) · 去重丢弃 {st['dropped']} · "
            f"剔除非本人 {st['foreign']} · 模型 {st['models']}"
        )
    print("[analyze] 完成 → data/<slug>/archive.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
