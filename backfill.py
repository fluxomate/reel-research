"""One-off: register existing on-disk scrapes (nike, hormozi) into the DB and
regenerate their dashboards with the current UI, reusing cached analyses
(only the cross-video pattern summary hits Gemini)."""
import json
from pathlib import Path

import db
from common import OUTPUT_DIR
from rank import score_reel
from analyze import Analysis, summarize_patterns
from report import render_report
from dashboard import render_dashboard, build_index
from pipeline import build_cfg

db.init_db()
SCORING = {"like_weight": 1, "comment_weight": 3, "rank_by": "engagement_rate"}

done = []
for adir in sorted(OUTPUT_DIR.iterdir()):
    raw = adir / "raw_reels.json"
    if not adir.is_dir() or not raw.exists():
        continue
    username = adir.name
    reels = json.loads(raw.read_text(encoding="utf-8"))
    cfg = build_cfg(lookback_days=30)
    cfg["scoring"] = SCORING
    for r in reels:
        score_reel(r, cfg)
    reels.sort(key=lambda r: r["_metrics"]["engagement_rate"], reverse=True)

    # keep only reels that already have a cached analysis (no new Gemini video calls)
    adir_an = adir / "analysis"
    results = []
    for reel in reels:
        code = reel.get("shortCode")
        jf = adir_an / f"{code}.json"
        if jf.exists():
            results.append({"reel": reel,
                            "analysis": Analysis.model_validate_json(jf.read_text(encoding="utf-8"))})
    if not results:
        continue
    cfg["top_n"] = len(results)
    print(f"@{username}: {len(results)} analyzed reels")
    patterns = summarize_patterns(username, results, cfg, profile_context=db.profile_context_string())
    render_report(username, results, patterns, cfg)
    dash = render_dashboard(username, results, patterns, cfg)
    sid = db.save_scrape(username, cfg, results, str(dash), patterns=patterns)
    print(f"   -> saved scrape #{sid}, dashboard refreshed")
    done.append(username)

build_index(done)
print("backfill complete:", done)
