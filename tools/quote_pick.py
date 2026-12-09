"""按关键词组导出可引用素材，便于写作时逐字复制。

用法：
    python tools/quote_pick.py <slug> --kw 周期,减半,熊市 --min-likes 0 --limit 20

输出格式刻意做成「日期 ♥ 点赞 / 推文 ID / 全文」，全文不截断——
写作时直接复制就能通过 verify_profile_quotes.py 的逐字校验。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--kw", default="", help="逗号分隔，命中任一即选中")
    ap.add_argument("--all", action="store_true", help="不筛关键词，按点赞倒序全量")
    ap.add_argument("--min-likes", type=int, default=0)
    ap.add_argument("--min-len", type=int, default=0, help="正文最短字数")
    ap.add_argument("--since", default="", help="YYYY-MM-DD 起")
    ap.add_argument("--until", default="", help="YYYY-MM-DD 止")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--order", choices=["likes", "time"], default="likes")
    args = ap.parse_args(argv)

    arc = json.loads((ROOT / "data" / args.slug / "archive.json").read_text(encoding="utf-8"))
    rows = arc["records"]
    kws = [k.strip() for k in args.kw.split(",") if k.strip()]

    pick = []
    for r in rows:
        text = r.get("text") or ""
        if len(text) < args.min_len:
            continue
        if (r.get("likes") or 0) < args.min_likes:
            continue
        day = (r.get("created_at") or "")[:10]
        if args.since and day < args.since:
            continue
        if args.until and day > args.until:
            continue
        if kws and not args.all and not any(k in text for k in kws):
            continue
        pick.append(r)

    pick.sort(key=(lambda r: -(r.get("likes") or 0)) if args.order == "likes" else (lambda r: r.get("created_at") or ""))

    print(f"# {args.slug} 共 {len(rows)} 条，筛选出 {len(pick)} 条，显示前 {min(args.limit, len(pick))}\n")
    for r in pick[: args.limit]:
        day = (r.get("created_at") or "")[:10]
        print(f"--- {day} ♥{r.get('likes')}  id={r.get('id')}")
        print(r["text"].strip())
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
