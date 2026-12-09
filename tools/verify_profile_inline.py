"""校验长文正文里内嵌的双引号引文是否逐字来自归档。

用法：
    python tools/verify_profile_inline.py <slug> [--kind profile|system]

这是第三轨校验，也是最容易漏的一轨——前两轨（`> ` 块引用、日期♥配对）
只检查显式标注过的引文，而写作时最常犯的错是把原文拆碎重拼后套一对引号
放进正文句子里，这种既不是块引用也没有日期，前两轨都抓不到。

只检查 `"..."`（半角），因为中文正文里的 “...” 都用来做强调而非引用，
混进来会刷出大量假阳性。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

P = r'[\s\u3000“”‘’\"\'（）()【】\[\]，。：；、！？,.:;!?/%\-\$\*\u2014\u2013~～]'


def n(s: str) -> str:
    return re.sub(P, "", s)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("slugs", nargs="*")
    ap.add_argument("--kind", choices=["profile", "system", "all"], default="all")
    ap.add_argument("--min", type=int, default=4, help="短于此长度的引号视为词语强调，跳过")
    args = ap.parse_args(argv)

    kinds = ["profiles", "systems"] if args.kind == "all" else (
        ["profiles"] if args.kind == "profile" else ["systems"]
    )

    root = Path(__file__).resolve().parent.parent
    total_bad = 0

    for folder in kinds:
        for path in sorted((root / "content" / folder).glob("*.md")):
            slug = path.stem
            if args.slugs and slug not in args.slugs:
                continue
            text = path.read_text(encoding="utf-8")
            arc = json.loads((root / "data" / slug / "archive.json").read_text(encoding="utf-8"))
            corpus = [n(r.get("text") or "") for r in arc["records"]]

            # 块引用里的内容由 verify_profile_quotes.py 负责，这里只看正文
            body = "\n".join(l for l in text.split("\n") if not l.startswith(">"))

            # 先匹配全部引号对（允许任意长度），再按长度过滤。
            # 若正则里写 {4,}，遇到 "女大" 这类短词会跳过起始引号，
            # 导致后续配对整体错位、刷出大量假阳性。
            pairs = re.findall(r'"([^"\n]*)"', body)
            seen: list[str] = []
            bad: list[str] = []
            for raw in pairs:
                q = n(raw)
                if len(q) < args.min or q in seen:
                    continue
                seen.append(q)
                if not any(q in t for t in corpus):
                    bad.append(raw)

            flag = "OK  " if not bad else "FAIL"
            print(f"[{flag}] {folder}/{slug}.md —— 行内引号 {len(seen)} 处 / 未命中 {len(bad)} 处")
            for b in bad:
                print("   ✗", b[:200])
            total_bad += len(bad)

    print(f"\n合计问题 {total_bad} 处")
    return 1 if total_bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
