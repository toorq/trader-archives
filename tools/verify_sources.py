"""溯源校验：每条记录、每个核心观点的链接必须真的指向该作者。

为什么需要这个脚本：X 的引用推文（quote）在 API 里既没有 "RT @" 前缀，
is_retweet 也是 false，采集时很容易把别人的推文当成本人的原创收进来。
实测三位作者共混入 127 条，其中憨巴龙王的 24 条核心观点里有 12 条
指向 @PhyrexNi / @0xSunNFT 等他人账号——而页面上只显示推文 id，
这个错误在补上可点击链接之前一直没人能发现。

用法：
    python tools/verify_sources.py            # 校验 data/ 下全部作者
    python tools/verify_sources.py web3feng   # 只校验一位
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CONFIG = ROOT / "config.json"

RE_URL = re.compile(r"^https://x\.com/([^/]+)/status/(\d+)$")


def check(slug: str, handle: str) -> tuple[int, list[str]]:
    path = DATA / slug / "archive.json"
    if not path.exists():
        return 0, [f"{slug}: 缺少 archive.json"]
    arc = json.loads(path.read_text(encoding="utf-8"))
    want = handle.lstrip("@").lower()
    problems: list[str] = []

    records = arc.get("records", [])
    by_id = {str(r.get("id")): r for r in records}

    for rec in records:
        url = rec.get("url") or ""
        m = RE_URL.match(url)
        if not m:
            problems.append(f"记录 {rec.get('id')} URL 格式异常: {url!r}")
        elif m.group(1).lower() != want:
            problems.append(f"记录 {rec.get('id')} 归属他人 @{m.group(1)}: {url}")
        elif m.group(2) != str(rec.get("id")):
            problems.append(f"记录 {rec.get('id')} URL 里的 id 不匹配: {url}")

    for model in arc.get("models", []):
        tid = str(model.get("tweet_id") or "")
        rec = by_id.get(tid)
        if rec is None:
            problems.append(f"观点 {model.get('ref')} 溯源 id 在记录中不存在: {tid}")
            continue
        url = rec.get("url") or ""
        m = RE_URL.match(url)
        if not m or m.group(1).lower() != want:
            problems.append(f"观点 {model.get('ref')} 指向他人: {url}")

    return len(records), problems


def main(argv: list[str]) -> int:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    authors = cfg["authors"]
    if argv:
        wanted = {a.lower() for a in argv}
        authors = [a for a in authors if a["slug"].lower() in wanted]
        if not authors:
            print(f"config.json 里没有这些作者: {', '.join(argv)}")
            return 1

    total_bad = 0
    for author in authors:
        slug, handle = author["slug"], author["handle"]
        n, problems = check(slug, handle)
        if problems:
            total_bad += len(problems)
            print(f"✗ {slug:14} {n:5} 条 · 问题 {len(problems)} 处")
            for p in problems[:12]:
                print(f"    {p}")
            if len(problems) > 12:
                print(f"    …另有 {len(problems) - 12} 处")
        else:
            print(f"✓ {slug:14} {n:5} 条 · 溯源全部指向 {handle}")

    print()
    if total_bad:
        print(f"失败：共 {total_bad} 处溯源问题")
        return 1
    print("溯源校验全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
