"""一条命令跑完整条流水线：collect → analyze → build。

  python run.py                    # 用 config 里的来源跑全部作者
  python run.py --source local     # 强制读 inbox/
  python run.py --author demo-perps --clean
  python run.py --serve            # 构建后起本地预览服务器
"""

from __future__ import annotations

import argparse
import functools
import http.server
import socketserver
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from pipeline import analyze, build, collect  # noqa: E402


def serve(directory: Path, port: int = 8000) -> None:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", port), handler) as httpd:
        print(f"\n预览地址: http://127.0.0.1:{port}/  (Ctrl+C 停止)")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n已停止")


def main() -> int:
    parser = argparse.ArgumentParser(description="Trader Archives 一键流水线")
    parser.add_argument("--source", default=None, help="local | twitterapi")
    parser.add_argument("--author", default=None, help="只处理单个 slug")
    parser.add_argument("--clean", action="store_true", help="构建前清空 build/")
    parser.add_argument("--serve", action="store_true", help="构建后启动本地预览")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    steps = [
        ("采集", lambda: collect.main(["--source", args.source] if args.source else [])),
        ("分析", lambda: analyze.main(["--author", args.author] if args.author else [])),
        ("构建", lambda: build.main(["--clean"] if args.clean else [])),
    ]
    for i, (name, fn) in enumerate(steps, 1):
        print(f"\n{'=' * 46}\n[{i}/{len(steps)}] {name}\n{'=' * 46}")
        code = fn()
        if code:
            print(f"{name} 失败，终止")
            return code

    if args.serve:
        serve(ROOT / "build", args.port)
    else:
        print(f"\n完成。产物在 {ROOT / 'build'}")
        print("本地预览: python run.py --serve")
    return 0


if __name__ == "__main__":
    sys.exit(main())
