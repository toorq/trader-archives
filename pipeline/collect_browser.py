"""浏览器登录态采集：调用 tools/browser_collect.js，把结果并入 inbox。

为什么单独一个模块而不是塞进 collect.py：
  collect.py 是纯标准库、可以在 CI 里跑；这条路需要 Node + Chrome + 已登录
  profile，环境依赖完全不同。混在一起会让 CI 也要装 Chrome。

设计要点：
  · 抓到的原始文件写 inbox/<slug>_browser.jsonl（可反复重跑、可离线）
  · 合并进 inbox/<slug>.jsonl 时复用 collect._merge_to_inbox，
    保证和 API 路径共用同一套去重 / 保留 upstream / 原子写逻辑
  · 浏览器路径无 key、无计费，所以不做增量提前停止：一次抓多少算多少，
    合并层会去重，多抓的部分不会变成重复数据
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .common import INBOX, ROOT, load_config, safe_slug

TOOLS = ROOT / "tools"
RAW_SUFFIX = "_browser.jsonl"


def browser_available() -> tuple[bool, str]:
    """检查 node 与 ws 依赖。返回 (可用, 原因)。"""
    node = shutil.which("node")
    if not node:
        return False, "未找到 node（浏览器采集需要 Node.js）"
    try:
        probe = subprocess.run(
            [node, "-e", "require('ws');process.exit(0)"],
            cwd=str(ROOT),
            capture_output=True,
            timeout=20,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return False, f"检查 ws 依赖失败: {exc}"
    if probe.returncode != 0:
        return False, "缺少依赖 ws，请运行 npm install ws"
    return True, ""


def collect_via_browser(
    slug: str,
    author: dict,
    cfg: dict,
    target: int = 2000,
    cdp_port: str = "",
    profile: str = "",
) -> list[dict]:
    """跑 browser_collect.js 拿到原始记录，返回本次抓到的条数列表。

    出错时返回空列表而不是抛异常 —— 采集失败不该让整条流水线挂掉，
    回退到已有 inbox 继续构建才是合理行为（和 API 路径一致）。
    """
    ok, why = browser_available()
    if not ok:
        print(f"  ! {why}，回退到本地文件")
        from .collect import load_local

        return load_local(slug, author, cfg)

    handle = author["handle"].lstrip("@")
    out = INBOX / f"{safe_slug(slug)}{RAW_SUFFIX}"
    cmd = [
        "node",
        str(TOOLS / "browser_collect.js"),
        "--handle",
        handle,
        "--out",
        str(out),
        "--target",
        str(target),
    ]

    env = dict(os.environ)
    if cdp_port:
        env["CDP_PORT"] = str(cdp_port)
    proxy = cfg["collect"].get("proxy")
    if proxy:
        env["BROWSER_PROXY"] = str(proxy)

    # 每条大约要 2-4 秒（滚动 + 等渲染），给足余量再超时。
    # 超时只是放弃本次抓取，已抓到的页在子进程里会写文件，不会白跑。
    budget = max(300, int(target / 4)) + 120
    print(f"  · 浏览器采集 @{handle}（目标 {target} 条，超时上限 {budget}s）")
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=budget,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        print(f"  ! 浏览器采集超时（{budget}s），回退到本地文件")
        from .collect import load_local

        return load_local(slug, author, cfg)

    # 把子进程的输出透传出来，否则抓取过程完全不可见
    for line in (proc.stdout or "").splitlines():
        if line.strip():
            print(f"    {line}")
    if proc.returncode != 0:
        for line in (proc.stderr or "").splitlines()[:6]:
            if line.strip():
                print(f"    {line}")
        print(f"  ! 浏览器采集失败（exit={proc.returncode}），回退到本地文件")
        from .collect import load_local

        return load_local(slug, author, cfg)

    if not out.exists():
        print("  ! 浏览器采集没有产出文件，回退到本地文件")
        from .collect import load_local

        return load_local(slug, author, cfg)

    rows: list[dict] = []
    with out.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                # 抓到一半被中断会留下半行，跳过即可，不要让整批作废
                continue

    # 关键：inbox 里存的是**归一化后**的记录（likes/retweets/created_at），
    # 而 browser_collect.js 输出的是 X 原生字段（likeCount/favorite_count）。
    # 不转换直接合并，会让 inbox 出现两种格式混排，分析层读到的互动量全是 0。
    from .collect import _merge_to_inbox, load_local, normalize_record

    normalized = []
    for row in rows:
        rec = normalize_record(row, slug, author, cfg)
        if rec:
            normalized.append(rec)

    if normalized:
        stats: dict = {}
        total = _merge_to_inbox(slug, normalized, stats=stats)
        print(
            f"  ✓ 浏览器抓取 {len(rows)} 条（归一化后 {len(normalized)} 条）并入归档"
            f"（新增 {stats.get('added', 0)} / 刷新 {stats.get('refreshed', 0)} / 合计 {total}）"
        )
    else:
        print("  · 浏览器没抓到可用的推文")

    return load_local(slug, author, cfg, quiet=True)
