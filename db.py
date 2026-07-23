"""SQLite persistence: brand profile (memory), watchlist, saved scrapes."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from common import DATA_DIR, OUTPUT_DIR, slug

DB_PATH = DATA_DIR / "data" / "app.db"


def _local_thumb(username: str, shortcode: str) -> str | None:
    """Prefer a locally-extracted frame (reliable) over the IG CDN url."""
    if not shortcode:
        return None
    f = OUTPUT_DIR / slug(username) / "frames" / shortcode / "scene_00.jpg"
    if f.exists():
        return f"/output/{slug(username)}/frames/{shortcode}/scene_00.jpg"
    return None


def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_db() -> None:
    with _conn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                brand_name TEXT DEFAULT '',
                what_we_do TEXT DEFAULT '',
                niche TEXT DEFAULT '',
                relevance TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS watchlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                note TEXT DEFAULT '',
                added_at TEXT DEFAULT (datetime('now')),
                last_scraped_at TEXT,
                active INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS scrapes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                lookback_days INTEGER,
                top_n INTEGER,
                reels_total INTEGER,
                reels_analyzed INTEGER,
                top_summary TEXT,        -- json: list of {shortCode,url,thumb,views,likes,comments,rate,hook}
                dashboard_path TEXT,
                patterns_json TEXT
            );
            """
        )
        # add patterns_json column to old DBs that may have been created earlier
        cols = {r["name"] for r in c.execute("PRAGMA table_info(scrapes)").fetchall()}
        if "patterns_json" not in cols:
            c.execute("ALTER TABLE scrapes ADD COLUMN patterns_json TEXT")
        # ensure single profile row exists
        if not c.execute("SELECT 1 FROM profile WHERE id=1").fetchone():
            c.execute("INSERT INTO profile (id) VALUES (1)")


# ---------------- profile ----------------
def get_profile() -> dict:
    with _conn() as c:
        r = c.execute("SELECT * FROM profile WHERE id=1").fetchone()
        return dict(r) if r else {}


def save_profile(data: dict) -> dict:
    with _conn() as c:
        c.execute(
            "UPDATE profile SET brand_name=?, what_we_do=?, niche=?, relevance=? WHERE id=1",
            (data.get("brand_name", ""), data.get("what_we_do", ""),
             data.get("niche", ""), data.get("relevance", "")),
        )
    return get_profile()


def profile_context_string() -> str:
    """Flatten the profile into a prompt-friendly block for Gemini."""
    p = get_profile()
    parts = []
    if p.get("brand_name"):
        parts.append(f"Brand: {p['brand_name']}")
    if p.get("what_we_do"):
        parts.append(f"What we do: {p['what_we_do']}")
    if p.get("niche"):
        parts.append(f"Niche: {p['niche']}")
    if p.get("relevance"):
        parts.append(f"What's relevant to us: {p['relevance']}")
    return "\n".join(parts)


# ---------------- watchlist ----------------
def list_watchlist() -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT * FROM watchlist ORDER BY added_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def add_watch(username: str, note: str = "") -> dict:
    username = username.lstrip("@").strip()
    with _conn() as c:
        c.execute(
            "INSERT OR IGNORE INTO watchlist (username, note) VALUES (?, ?)",
            (username, note),
        )
        if note:
            c.execute("UPDATE watchlist SET note=? WHERE username=?", (note, username))
        r = c.execute("SELECT * FROM watchlist WHERE username=?", (username,)).fetchone()
        return dict(r)


def remove_watch(watch_id: int) -> None:
    with _conn() as c:
        c.execute("DELETE FROM watchlist WHERE id=?", (watch_id,))


def mark_scraped(username: str) -> None:
    with _conn() as c:
        c.execute(
            "UPDATE watchlist SET last_scraped_at=datetime('now') WHERE username=?",
            (username,),
        )


# ---------------- scrapes ----------------
def save_scrape(username: str, cfg: dict, results: list[dict], dashboard_path: str,
                patterns: dict | None = None) -> int:
    summary = []
    for r in results:
        reel = r["reel"]
        a = r.get("analysis")
        m = reel.get("_metrics", {})
        summary.append({
            "shortCode": reel.get("shortCode"),
            "url": reel.get("url"),
            "thumb": _local_thumb(username, reel.get("shortCode")) or reel.get("displayUrl"),
            "views": m.get("views", 0),
            "likes": m.get("likes", 0),
            "comments": m.get("comments", 0),
            "rate": m.get("engagement_rate", 0),
            "hook": getattr(a, "hook_spoken", "") if a else "",
        })
    analyzed = sum(1 for r in results if r.get("analysis"))
    with _conn() as c:
        cur = c.execute(
            """INSERT INTO scrapes
               (username, lookback_days, top_n, reels_total, reels_analyzed,
                top_summary, dashboard_path, patterns_json)
               VALUES (?,?,?,?,?,?,?,?)""",
            (username, cfg.get("lookback_days"), cfg.get("top_n"),
             len(results), analyzed, json.dumps(summary), dashboard_path,
             json.dumps(patterns) if patterns else None),
        )
        return cur.lastrowid


def _hydrate(d: dict) -> dict:
    d["top_summary"] = json.loads(d.get("top_summary") or "[]")
    pj = d.get("patterns_json")
    d["patterns"] = json.loads(pj) if pj else None
    return d


def list_scrapes(limit: int = 100) -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT * FROM scrapes ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_hydrate(dict(r)) for r in rows]


def get_scrape(scrape_id: int) -> dict | None:
    with _conn() as c:
        r = c.execute("SELECT * FROM scrapes WHERE id=?", (scrape_id,)).fetchone()
        if not r:
            return None
        return _hydrate(dict(r))


def stats() -> dict:
    with _conn() as c:
        watched = c.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0]
        scrapes = c.execute("SELECT COUNT(*) FROM scrapes").fetchone()[0]
        reels = c.execute("SELECT COALESCE(SUM(reels_analyzed),0) FROM scrapes").fetchone()[0]
        return {"watched": watched, "scrapes": scrapes, "reels_analyzed": reels}
