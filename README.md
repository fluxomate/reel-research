# Reel Research — Instagram Competitor Intelligence

### 📺 Watch the build

[![Watch on YouTube](https://img.youtube.com/vi/BVsH_pqVLRw/maxresdefault.jpg)](https://youtu.be/BVsH_pqVLRw)

> This whole app was built live in the video above — from empty folder to
> deployed multi-user tool — using [Claude Code](https://claude.com/claude-code).

---

Pulls a competitor's reels from the last 30/60 days, ranks the top performers by
engagement, then uses Gemini to produce a **transcript + frame-by-frame visual
breakdown + hook analysis** for each. Ships as a local FastAPI web app with:

- Animated live-scrape visualization (real reel thumbnails, per-stage progress)
- A **Memory** profile of your brand/niche that gets injected into every AI analysis
- A **Watchlist** and multi-account batch scraping
- A **Claude-powered chat** with deep context on each scrape (transcripts, hooks, patterns)
- Persisted history (SQLite) — every scrape is saved and re-openable

Built end-to-end with [Claude Code](https://claude.com/claude-code) as a personal
research tool for content strategy. MIT-licensed — fork it, run it, tweak it.

> **How this repo was written.** Every file here — the FastAPI backend, the SQLite
> layer, the aurora-glass frontend, the pipeline, the live-run animation, the chat
> integration — was written in one long conversation with Claude Code. The
> conversation covers the reasoning, the mistakes, the fixes. It's an example of
> what a single-user local app looks like when a human and an agent build it
> together over a few sessions.

---

## 1. Setup (one time)

### Get your API keys
- **Apify** → https://console.apify.com/settings/integrations → copy your Personal API token (`apify_api_...`). Free tier includes $5/mo credit, no card.
- **Gemini** → https://aistudio.google.com/apikey → Create API key → copy it (`AIza...`). Free tier, no card.

> You never connect or log into your own Instagram — Apify does the scraping.

### Install
```powershell
cd "Instagram Scraper"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Add your keys
Copy `.env.example` to `.env` and paste your two keys in:
```
APIFY_TOKEN=apify_api_...your token...
GEMINI_API_KEY=AIza...your key...
```

---

## 2. Configure what to research

Edit `config.yaml`:
```yaml
accounts:        # competitor handles (no @)
  - nike
  - gymshark
lookback_days: 30   # or 60
top_n: 8            # how many top reels to deep-analyze per account
scoring:
  rank_by: engagement_rate   # or engagement_score
```

---

## 3. Run

```powershell
python main.py                 # all accounts in config.yaml
python main.py nike            # just one account (overrides config)
python main.py nike --fresh    # ignore cache, re-pull from Apify
```

Reports land in `output/<account>/report.md`, with downloaded clips in
`output/<account>/videos/` and the raw scrape cached in `raw_reels.json`
(delete it or use `--fresh` to re-scrape).

---

## How ranking works

Instagram only exposes **likes, comments, and views** for other people's posts
(saves and shares are private to the owner). The score uses:

- `engagement_score = likes·1 + comments·3`
- `engagement_rate  = (likes + comments) / views`  ← default, best for spotting outliers

Tune the weights and `rank_by` in `config.yaml`.

## Cost notes
- Apify: a few cents to ~$1 per account depending on post volume.
- Gemini: `gemini-2.5-flash` is cheap; the free tier covers light daily use.
  Cost scales with `top_n` (videos analyzed) — keep it at 5–10 to stay light.
