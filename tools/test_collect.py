"""增量采集的回归测试：不碰真实数据，全在临时目录里跑。

核心要证明的四件事：
  1. 合并不会丢历史（原来 "w" 覆盖会丢）
  2. 按 id 去重，同一条不会被写两次
  3. 旧记录的 upstream 分类不被新抓取的脏数据覆盖
  4. 互动量会随新数据刷新（点赞数会涨）

用 unittest 而不是 pytest，因为项目零依赖，不能为了测试引入 pytest。
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import collect  # noqa: E402


class MergeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self._orig_inbox = collect.INBOX
        self._orig_data = collect.DATA
        collect.INBOX = self.tmp / "inbox"
        collect.DATA = self.tmp / "data"
        collect.INBOX.mkdir(parents=True)

    def tearDown(self) -> None:
        collect.INBOX = self._orig_inbox
        collect.DATA = self._orig_data
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_inbox(self, slug: str, rows: list[dict]) -> None:
        path = collect.INBOX / f"{slug}.jsonl"
        with path.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    def _read_inbox(self, slug: str) -> list[dict]:
        path = collect.INBOX / f"{slug}.jsonl"
        return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]

    def test_merge_keeps_history(self):
        """核心用例：已有 100 条，只来 3 条新推，合并后必须是 103 条。

        原实现用 "w" 覆盖，这里会变成 3 条 —— 这正是之前会丢数据的原因。
        """
        existing = [{"id": str(i), "date": f"2026-01-{i:02d} 00:00", "text": f"old {i}"} for i in range(1, 101)]
        self._write_inbox("t", existing)

        fresh = [{"id": str(i), "date": f"2026-02-{i:02d} 00:00", "text": f"new {i}"} for i in range(200, 203)]
        total = collect._merge_to_inbox("t", fresh)

        self.assertEqual(total, 103)
        self.assertEqual(len(self._read_inbox("t")), 103)
        ids = {r["id"] for r in self._read_inbox("t")}
        self.assertIn("1", ids, "历史记录丢失")
        self.assertIn("202", ids, "新记录没写入")

    def test_merge_dedupes_by_id(self):
        """同一条推抓两次，只能有一条。"""
        self._write_inbox("t", [{"id": "42", "date": "2026-01-01 00:00", "text": "a", "likes": 5}])
        collect._merge_to_inbox("t", [{"id": "42", "date": "2026-01-01 00:00", "text": "a", "likes": 5}])
        rows = self._read_inbox("t")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "42")

    def test_refresh_metrics_but_keep_upstream(self):
        """重复条目：互动量要刷新，但上游分类不能被空值冲掉。

        upstream 是分析层/数据集给的人工分类，重抓推文时拿不到，
        如果被 None 覆盖，板块分类会整片丢失。
        """
        self._write_inbox(
            "t",
            [{
                "id": "7",
                "date": "2026-01-01 00:00",
                "text": "a",
                "favoriteCount": 10,
                "upstream": {"domainId": "01_position", "domainName": "仓位管理"},
            }],
        )
        collect._merge_to_inbox(
            "t",
            [{"id": "7", "date": "2026-01-01 00:00", "text": "a", "favoriteCount": 99, "upstream": {}}],
        )
        row = self._read_inbox("t")[0]
        self.assertEqual(row["favoriteCount"], 99, "互动量没刷新")
        self.assertEqual(row["upstream"]["domainId"], "01_position", "upstream 分类被冲掉了")

    def test_empty_fresh_does_not_clobber(self):
        """抓到 0 条时不能把已有文件清空。"""
        self._write_inbox("t", [{"id": "1", "date": "2026-01-01 00:00", "text": "a"}])
        total = collect._merge_to_inbox("t", [])
        self.assertEqual(total, 1)
        self.assertEqual(len(self._read_inbox("t")), 1)

    def test_sorted_desc(self):
        """合并结果按时间倒序，方便人工核对最新几条。"""
        self._write_inbox("t", [{"id": "1", "date": "2026-01-01 00:00", "text": "a"}])
        collect._merge_to_inbox("t", [{"id": "2", "date": "2026-03-01 00:00", "text": "b"}])
        rows = self._read_inbox("t")
        self.assertEqual(rows[0]["id"], "2")

    def test_corrupt_line_skipped(self):
        """inbox 里有一行坏 JSON 时，不该让整次同步崩掉。"""
        path = collect.INBOX / "t.jsonl"
        path.write_text(
            '{"id":"1","date":"2026-01-01 00:00","text":"a"}\n{坏行}\n',
            encoding="utf-8",
        )
        total = collect._merge_to_inbox("t", [{"id": "2", "date": "2026-02-01 00:00", "text": "b"}])
        self.assertEqual(total, 2)


class ProxyTest(unittest.TestCase):
    def test_proxy_applied_to_x_hosts(self):
        cfg = {"collect": {}}
        self.assertEqual(
            collect._proxy_for("https://api.twitterapi.io/x", cfg), "http://127.0.0.1:7890"
        )
        self.assertEqual(
            collect._proxy_for("https://api.x.com/2/users", cfg), "http://127.0.0.1:7890"
        )

    def test_no_proxy_for_github(self):
        """GitHub 不需要代理，走了反而可能变慢或被墙得更死。"""
        cfg = {"collect": {}}
        self.assertEqual(collect._proxy_for("https://github.com/x", cfg), "")

    def test_proxy_can_be_disabled(self):
        cfg = {"collect": {"proxy": ""}}
        self.assertEqual(collect._proxy_for("https://api.x.com/2", cfg), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
