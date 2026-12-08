"""交易系统总结的溯源校验。

要防的两类错：
1. src 里的推文 id 不存在（手抄错、或引用了被去重/剔除的记录）；
2. src 指向别人的推文——这套总结是「转述他的系统」，一旦挂到别人头上就是伪造。

第二条尤其重要：采集时混入的他人推文已经被 analyze 剔除了，但如果
systems.json 是在剔除之前写的，id 可能还留在里面。

用法：
    python tools/verify_systems.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SYSTEMS = ROOT / "content" / "systems.json"
CONFIG = ROOT / "config.json"

RE_URL = re.compile(r"^https://x\.com/([^/]+)/status/(\d+)$")


def main() -> int:
    if not SYSTEMS.exists():
        print(f"缺少 {SYSTEMS}")
        return 1
    systems = json.loads(SYSTEMS.read_text(encoding="utf-8"))
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    handles = {a["slug"]: a["handle"].lstrip("@") for a in cfg["authors"]}

    total_bad = 0
    for slug, sysdef in systems.items():
        if slug.startswith("_"):
            continue
        if slug not in handles:
            print(f"✗ {slug}: config.json 里没有这个作者")
            total_bad += 1
            continue
        arc_path = DATA / slug / "archive.json"
        if not arc_path.exists():
            print(f"✗ {slug}: 缺少 archive.json")
            total_bad += 1
            continue
        by_id = {str(r["id"]): r for r in json.loads(arc_path.read_text(encoding="utf-8"))["records"]}
        want = handles[slug].lower()

        problems: list[str] = []
        n_src = 0
        for item in sysdef.get("items", []):
            for tid in item.get("src", []):
                n_src += 1
                rec = by_id.get(str(tid))
                if rec is None:
                    problems.append(f'[{item.get("k")}] id {tid} 不在归档中')
                    continue
                m = RE_URL.match(rec.get("url") or "")
                if not m:
                    problems.append(f'[{item.get("k")}] id {tid} URL 异常: {rec.get("url")}')
                elif m.group(1).lower() != want:
                    problems.append(f'[{item.get("k")}] id {tid} 属于 @{m.group(1)}')

        # 结构完整性：七个字段一个都不能少
        need = ["市场", "优势来源", "入场", "仓位与杠杆", "出场", "资金管理", "失效条件"]
        got = [i.get("k") for i in sysdef.get("items", [])]
        for k in need:
            if k not in got:
                problems.append(f"缺少字段「{k}」")

        if problems:
            total_bad += len(problems)
            print(f"✗ {slug:14} 溯源 {n_src} 条 · 问题 {len(problems)} 处")
            for p in problems:
                print(f"    {p}")
        else:
            print(f"✓ {slug:14} 溯源 {n_src} 条 · 七段结构完整 · 全部指向 @{handles[slug]}")

    print()
    if total_bad:
        print(f"失败：共 {total_bad} 处问题")
        return 1
    print("交易系统溯源校验全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
