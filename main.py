"""Instagram competitor-research scraper — orchestrator.

Usage:
    python main.py                 # run all accounts in config.yaml
    python main.py nike gymshark   # override accounts from the CLI
    python main.py --fresh         # ignore cached scrapes, re-pull from Apify
"""
from __future__ import annotations

import sys

from common import load_config
from scrape import scrape_account
from rank import rank_reels
from analyze import analyze_top_reels, summarize_patterns
from report import render_report
from dashboard import render_dashboard, build_index


def run(accounts: list[str], fresh: bool = False) -> None:
    cfg = load_config()
    done = []
    for username in accounts:
        username = username.lstrip("@").strip()
        print(f"\n=== @{username} ===")

        reels = scrape_account(username, cfg, force=fresh)
        if not reels:
            print("  no reels found in window, skipping")
            continue

        top = rank_reels(reels, cfg)
        print(f"  ranked -> analyzing top {len(top)}")

        results = analyze_top_reels(username, top, cfg, force=fresh)
        patterns = summarize_patterns(username, results, cfg)
        md = render_report(username, results, patterns, cfg)
        print(f"  [done] markdown: {md}")
        print("  extracting frames + building dashboard...")
        html_path = render_dashboard(username, results, patterns, cfg)
        print(f"  [done] dashboard: {html_path}")
        done.append(username)

    if done:
        idx = build_index(done)
        print(f"\n[done] index of all dashboards: {idx}")


def main() -> None:
    args = [a for a in sys.argv[1:]]
    fresh = "--fresh" in args
    cli_accounts = [a for a in args if not a.startswith("--")]

    accounts = cli_accounts or load_config()["accounts"]
    if not accounts:
        raise SystemExit("No accounts. Add some to config.yaml or pass on the CLI.")
    run(accounts, fresh=fresh)


if __name__ == "__main__":
    main()
