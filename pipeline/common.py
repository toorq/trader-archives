"""公共工具：路径、配置、文本清洗、CSV 输出。"""

from __future__ import annotations

import csv
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
INBOX = ROOT / "inbox"
DATA = ROOT / "data"
BUILD = ROOT / "build"
TEMPLATES = ROOT / "templates"

# t.co 短链、@提及前的零宽字符、多余空白
_RE_URL = re.compile(r"https?://t\.co/\w+")
_RE_MD_URL = re.compile(r"https?://\S+")
_RE_SPACE = re.compile(r"[ \t\u00a0\u3000]+")
_RE_NEWLINES = re.compile(r"\n{3,}")
_RE_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_RE_HASHTAG = re.compile(r"(?<!\w)#(\w+)")
_RE_MENTION = re.compile(r"(?<!\w)@(\w{1,15})")


def load_config() -> dict:
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def read_json(path: Path, default=None):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    """CSV 统一带 BOM，Excel / Numbers 双击不乱码。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def clean_text(text: str, strip_urls: bool = False) -> str:
    if not text:
        return ""
    text = html.unescape(text)
    text = _RE_CTRL.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _RE_URL.sub("", text)
    if strip_urls:
        text = _RE_MD_URL.sub("", text)
    text = _RE_SPACE.sub(" ", text)
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = _RE_NEWLINES.sub("\n\n", text)
    return text.strip()


def normalize_key(text: str) -> str:
    """用于去重的指纹：去掉所有非文字字符后取摘要。"""
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", text.lower())


def excerpt(text: str, limit: int = 150) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    if len(flat) <= limit:
        return flat
    return flat[:limit].rstrip() + "…"


def tags_in(text: str) -> list[str]:
    return _RE_HASHTAG.findall(text)


def mentions_in(text: str) -> list[str]:
    return _RE_MENTION.findall(text)


def safe_slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9\u4e00-\u9fff-]+", "-", value.lower()).strip("-")
    return slug or "author"
