"""Step 2: score and rank reels by engagement, return the top N.

Note on metrics: Instagram only exposes likes, comments, and view/play counts
for other people's posts. Saves and shares are private to the post owner, so
they cannot be part of the score here.
"""
from __future__ import annotations


def _num(reel: dict, *keys: str) -> int:
    for k in keys:
        v = reel.get(k)
        if isinstance(v, (int, float)):
            return int(v)
    return 0


def score_reel(reel: dict, cfg: dict) -> dict:
    likes = _num(reel, "likesCount")
    comments = _num(reel, "commentsCount")
    # Instagram shows "plays" as the headline view count on reels -> videoPlayCount.
    # videoViewCount is an older/lower metric and undercounts; use it only as fallback.
    views = _num(reel, "videoPlayCount", "videoViewCount")

    sc = cfg["scoring"]
    engagement_score = likes * sc["like_weight"] + comments * sc["comment_weight"]
    engagement_rate = (likes + comments) / views if views > 0 else 0.0

    reel["_metrics"] = {
        "likes": likes,
        "comments": comments,
        "views": views,
        "engagement_score": engagement_score,
        "engagement_rate": round(engagement_rate, 4),
    }
    return reel


def rank_reels(reels: list[dict], cfg: dict) -> list[dict]:
    scored = [score_reel(r, cfg) for r in reels]
    rank_by = cfg["scoring"]["rank_by"]
    scored.sort(key=lambda r: r["_metrics"][rank_by], reverse=True)
    return scored[: cfg["top_n"]]
