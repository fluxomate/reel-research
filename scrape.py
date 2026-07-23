"""Step 1: pull reel metadata for an account via the Apify Instagram scraper.

Results are cached to output/<username>/raw_reels.json so re-runs are free
(delete that file to force a fresh scrape).
"""
from __future__ import annotations

import json
from pathlib import Path

from apify_client import ApifyClient

from common import account_dir, require_env


def scrape_account(username: str, cfg: dict, force: bool = False) -> list[dict]:
    cache = account_dir(username) / "raw_reels.json"
    if cache.exists() and not force:
        print(f"  [cache] using existing scrape for @{username}")
        return json.loads(cache.read_text(encoding="utf-8"))

    client = ApifyClient(require_env("APIFY_TOKEN"))

    run_input = {
        "directUrls": [f"https://www.instagram.com/{username}/"],
        "resultsType": "posts",
        "resultsLimit": cfg["results_limit"],
        "onlyPostsNewerThan": f"{cfg['lookback_days']} days",
        "addParentData": False,
    }

    print(f"  [apify] scraping @{username} (last {cfg['lookback_days']} days)...")
    run = client.actor(cfg["apify"]["actor"]).call(run_input=run_input)

    # apify-client returns a dict on older versions and a Run object on newer ones.
    dataset_id = (
        run["defaultDatasetId"] if isinstance(run, dict)
        else getattr(run, "default_dataset_id", None) or getattr(run, "defaultDatasetId")
    )

    items: list[dict] = []
    for item in client.dataset(dataset_id).iterate_items():
        items.append(item)

    # Keep only video reels (skip photos/carousels).
    reels = [
        it for it in items
        if it.get("type") == "Video" or it.get("productType") == "clips"
    ]

    cache.write_text(json.dumps(reels, indent=2, default=str), encoding="utf-8")
    print(f"  [apify] got {len(reels)} reels (of {len(items)} posts total)")
    return reels
