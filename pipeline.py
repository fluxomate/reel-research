"""Callable pipeline used by both the CLI (main.py) and the web app (app.py).

run_account() runs scrape -> rank -> analyze -> frames -> dashboard for one
account, emitting progress events through an optional callback so the UI can
visualize it live.
"""
from __future__ import annotations

from common import load_config
from scrape import scrape_account
from rank import rank_reels
from analyze import analyze_top_reels, summarize_patterns
from report import render_report
from dashboard import render_dashboard, build_index
import db


def build_cfg(lookback_days: int | None = None, top_n: int | None = None) -> dict:
    cfg = load_config()
    if lookback_days:
        cfg["lookback_days"] = int(lookback_days)
    if top_n:
        cfg["top_n"] = int(top_n)
    return cfg


def run_account(username: str, cfg: dict, progress=None, force: bool = False) -> dict:
    username = username.lstrip("@").strip()

    def emit(**kw):
        if progress:
            progress(username=username, **kw)

    profile_ctx = db.profile_context_string()

    emit(stage="scrape", message=f"Scraping @{username} (last {cfg['lookback_days']} days)")
    reels = scrape_account(username, cfg, force=force)
    if not reels:
        emit(stage="account_error", message="No reels found in this window")
        return {"username": username, "ok": False, "reason": "no reels"}

    emit(stage="rank", message=f"Ranking {len(reels)} reels by engagement",
         reels_total=len(reels))
    top = rank_reels(reels, cfg)

    results = analyze_top_reels(
        username, top, cfg, force=force, progress=progress, profile_context=profile_ctx
    )

    emit(stage="patterns", message="Finding cross-video patterns")
    patterns = summarize_patterns(username, results, cfg, profile_context=profile_ctx)

    emit(stage="dashboard", message="Extracting frames + building dashboard")
    render_report(username, results, patterns, cfg)
    dash = render_dashboard(username, results, patterns, cfg)

    scrape_id = db.save_scrape(username, cfg, results, str(dash), patterns=patterns)
    db.mark_scraped(username)

    emit(stage="account_done", message=f"Done — @{username}",
         scrape_id=scrape_id, analyzed=sum(1 for r in results if r.get("analysis")))
    return {"username": username, "ok": True, "scrape_id": scrape_id,
            "dashboard": str(dash)}


def run_batch(usernames: list[str], cfg: dict, progress=None, force: bool = False) -> list[dict]:
    out = []
    total = len(usernames)
    for i, u in enumerate(usernames, 1):
        if progress:
            progress(stage="batch", message=f"Account {i}/{total}: @{u}",
                     account_index=i, account_total=total, username=u.lstrip("@").strip())
        out.append(run_account(u, cfg, progress=progress, force=force))
    build_index([r["username"] for r in out if r.get("ok")])
    if progress:
        progress(stage="all_done", message="All accounts complete",
                 results=[{"username": r["username"], "ok": r.get("ok"),
                           "scrape_id": r.get("scrape_id")} for r in out])
    return out
