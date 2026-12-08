"""按关键词在归档里找推文，输出 id/日期/点赞，用于给交易系统总结找依据。

用法：
    python tools/find_tweet.py <slug> <关键词> [更多关键词...]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 1
    slug, keys = argv[0], argv[1:]
    arc = json.loads((DATA / slug / "archive.json").read_text(encoding="utf-8"))
    for key in keys:
        hits = [r for r in arc["records"] if key in (r.get("text") or "")]
        hits.sort(key=lambda r: -(r.get("likes") or 0))
        print(f"## {key} —— {len(hits)} 条")
        for r in hits[:4]:
            text = (r.get("text") or "").replace("\n", " ")
            print(f'   {r["id"]}  {r["created_at"][:10]}  ♥{r.get("likes")}  {text[:150]}')
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
