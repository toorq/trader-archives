"""校验长文里的块引用是否逐字来自归档，以及「日期+♥」配对是否对得上。

用法：
    python tools/verify_profile_quotes.py <slug> [--kind profile|system]

两轨校验：
  1) 块引用（`> ` 开头的行）按 …… / ... 切段，各段去掉标点与空白后，
     必须能作为某条推文的子串找到。改字、删词、拼接都会在这里暴露。
  2) 「（YYYY-MM-DD，♥N）」这类标注，日期必须存在，且当天的推文里
     必须真的有一条点赞数是 N。
"""

from __future__ import annotations

import argparse
import json
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")

P = (r'[\s\u3000\u200b-\u200f\u2028\u2029\ufeff“”‘’\"\'（）()【】\[\]，。：；、！？,.:;!?/%\-\$\*'
     r'\u2014\u2013~～]')

# 标注里的日期可能带点赞，也可能只有日期
_RE_DATE = re.compile(r"（(19|20)\d\d-\d\d-\d\d[^）]*）")
_RE_LIKES = re.compile(r"（♥[\d,]*）")
_RE_SAME = re.compile(r"（同上）")


def n(s: str) -> str:
    return re.sub(P, "", s)


def strip_marks(q: str) -> str:
    return _RE_SAME.sub("", _RE_LIKES.sub("", _RE_DATE.sub("", q)))


def segments(q: str) -> list[str]:
    parts = [n(x) for x in re.split(r"……|\.{3,}", strip_marks(q))]
    return [p for p in parts if len(p) >= 6]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("slugs", nargs="*", help="不填则检查 content/profiles + content/systems 下的全部文章")
    ap.add_argument("--kind", choices=["profile", "system", "all"], default="all")
    args = ap.parse_args(argv)

    kinds = ["profiles", "systems"] if args.kind == "all" else (
        ["profiles"] if args.kind == "profile" else ["systems"]
    )

    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    targets: list[tuple[str, Path]] = []
    for folder in kinds:
        for path in sorted((root / "content" / folder).glob("*.md")):
            if args.slugs and path.stem not in args.slugs:
                continue
            targets.append((folder, path))

    total_bad = 0
    for folder, path in targets:
        slug = path.stem
        text = path.read_text(encoding="utf-8")
        arc = json.loads((root / "data" / slug / "archive.json").read_text(encoding="utf-8"))
        rows = arc["records"]
        corpus = [n(r.get("text") or "") for r in rows]

        quotes = [
            q for q in re.findall(r"^> (.+)$", text, re.M)
            if not q.startswith(("本文基于", "归档说明"))
        ]

        bad: list[str] = []
        for q in quotes:
            segs = segments(q)
            if not segs:
                continue
            if not all(any(s in t for t in corpus) for s in segs):
                bad.append(q)

        # 日期 + ♥ 配对
        by_date: dict[str, set] = {}
        for r in rows:
            by_date.setdefault((r["created_at"] or "")[:10], set()).add(r.get("likes"))
        pairs = re.findall(r"（((?:19|20)\d\d-\d\d-\d\d)[，,]\s*♥([\d,]+)", text)
        bad_pairs = [
            (d, l) for d, l in pairs if int(l.replace(",", "")) not in by_date.get(d, set())
        ]

        flag = "OK  " if not bad and not bad_pairs else "FAIL"
        print(f"[{flag}] {folder}/{slug}.md —— 引文 {len(quotes)} 条 / 未匹配 {len(bad)} · "
              f"日期♥配对 {len(pairs)} 处 / 未命中 {len(bad_pairs)}")

        for q in bad:
            print("  --- 未匹配引文")
            print("   ", q[:260])
            for s in segments(q):
                if not any(s in t for t in corpus):
                    best = max(
                        rows,
                        key=lambda r: sum(1 for a, b in zip(s, n(r.get("text") or "")) if a == b),
                    )
                    print("    FAIL片段:", s[:160])
                    print("    最相近记录:", best["created_at"][:10],
                          (best.get("text") or "")[:220].replace("\n", "⏎"))

        for d, l in bad_pairs:
            print(f"   配对失败 {d} ♥{l} —— 当天实际点赞: {sorted(by_date.get(d, []))}")

        total_bad += len(bad) + len(bad_pairs)

    print(f"\n合计问题 {total_bad} 处")
    return 1 if total_bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
