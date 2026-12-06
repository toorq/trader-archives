"""离线验证两种 API 的响应字段能正确归一化（不发真实请求）。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.collect import normalize_record  # noqa: E402
from pipeline.common import load_config  # noqa: E402

CFG = load_config()
AUTHOR = {"handle": "@demo_perps"}

# 1) twitterapi.io /twitter/user/last_tweets 的单条 tweet 形状（驼峰命名）
TWITTERAPI_IO = {
    "id": "1826100000000000001",
    "url": "https://x.com/demo_perps/status/1826100000000000001",
    "text": "永续合约的盘口深度不是用来猜方向的，是用来估算你的出场成本的。",
    "source": "Twitter for iPhone",
    "retweetCount": 264,
    "replyCount": 87,
    "likeCount": 1284,
    "quoteCount": 43,
    "viewCount": 217654,
    "createdAt": "Fri Nov 28 09:12:00 +0000 2026",
    "lang": "zh",
    "bookmarkCount": 51,
    "isReply": False,
    "inReplyToId": None,
    "conversationId": "1826100000000000001",
    "author": {"userName": "demo_perps", "name": "阿岩"},
}

# 2) X 官方 API v2 的单条 tweet 形状（下划线 + public_metrics 嵌套）
X_API_V2 = {
    "id": "1826100000000000002",
    "text": "资金费率的本质是多空双方的保险费，不是方向信号，这一点被反复误解。",
    "created_at": "2026-11-25T14:40:00.000Z",
    "lang": "zh",
    "public_metrics": {
        "retweet_count": 98,
        "reply_count": 31,
        "like_count": 642,
        "quote_count": 12,
        "bookmark_count": 20,
        "impression_count": 41000,
    },
    "edit_history_tweet_ids": ["1826100000000000002"],
}

# 3) 零互动的推文：验证 0 不会被 `or` 链吞掉
ZERO = {
    "id": "1826100000000000003",
    "text": "做市这件事最反直觉的地方：你的利润来自价差，但你的风险来自库存。",
    "createdAt": "Sun Nov 22 03:05:00 +0000 2026",
    "likeCount": 0,
    "retweetCount": 0,
    "replyCount": 0,
    "quoteCount": 0,
}

# 4) 转推：应被标记
RETWEET = {
    "id": "1826100000000000004",
    "text": "RT @someone: 这条是转推，正文足够长以通过最短字数过滤，应该被标记出来。",
    "createdAt": "Sun Nov 20 11:30:00 +0000 2026",
    "likeCount": 5,
}


def show(name, record):
    rec = normalize_record(record, "demo-perps", AUTHOR, CFG)
    if rec is None:
        print(f"{name}: 被过滤（正文过短）")
        return
    print(f"{name}:")
    print(f"  id       {rec['id']}")
    print(f"  time     {rec['created_at']}")
    print(f"  互动     likes={rec['likes']} rt={rec['retweets']} reply={rec['replies']} quote={rec['quotes']}")
    print(f"  retweet  {rec['is_retweet']}")
    print(f"  url      {rec['url']}")


if __name__ == "__main__":
    show("twitterapi.io", TWITTERAPI_IO)
    show("X API v2", X_API_V2)
    show("零互动", ZERO)
    show("转推", RETWEET)
