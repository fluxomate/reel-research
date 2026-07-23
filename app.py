"""FastAPI backend for the Instagram Reel Research app.

Run:  python run_app.py    (then open http://127.0.0.1:8000)
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import (FileResponse, JSONResponse, StreamingResponse,
                               Response)
from fastapi.staticfiles import StaticFiles

import db
import chat as chat_module
from common import ROOT, OUTPUT_DIR
from pipeline import build_cfg, run_batch

app = FastAPI(title="Reel Research")
db.init_db()
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

WEB = ROOT / "web"


# ---- simple password gate (HTTP Basic Auth) ----
# Set DEMO_USER + DEMO_PASSWORD in the environment to lock the app behind a
# login prompt. If they're unset (e.g. local dev), the app stays open.
_AUTH_USER = os.getenv("DEMO_USER", "")
_AUTH_PASS = os.getenv("DEMO_PASSWORD", "")


@app.middleware("http")
async def _basic_auth(request: Request, call_next):
    if not _AUTH_PASS:  # auth disabled when no password configured
        return await call_next(request)

    def _unauthorized():
        return Response(
            "Authentication required", status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="Reel Research"'},
        )

    header = request.headers.get("authorization", "")
    if not header.startswith("Basic "):
        return _unauthorized()
    try:
        decoded = base64.b64decode(header[6:]).decode("utf-8")
        user, _, pwd = decoded.partition(":")
    except Exception:
        return _unauthorized()
    ok_user = secrets.compare_digest(user, _AUTH_USER)
    ok_pass = secrets.compare_digest(pwd, _AUTH_PASS)
    if not (ok_user and ok_pass):
        return _unauthorized()
    return await call_next(request)

# ---- in-memory job registry (single local user) ----
JOBS: dict[str, dict] = {}
_lock = threading.Lock()


def _new_job(usernames, cfg) -> str:
    jid = uuid.uuid4().hex[:12]
    with _lock:
        JOBS[jid] = {
            "id": jid, "status": "running", "usernames": usernames,
            "cfg": {"lookback_days": cfg["lookback_days"], "top_n": cfg["top_n"]},
            "events": [], "seq": 0, "error": None,
        }
    return jid


def _push(jid: str, event: dict):
    with _lock:
        j = JOBS.get(jid)
        if not j:
            return
        j["seq"] += 1
        event = {**event, "seq": j["seq"], "t": time.time()}
        j["events"].append(event)


def _run_job(jid: str, usernames, cfg, force):
    def progress(**kw):
        _push(jid, kw)
    try:
        results = run_batch(usernames, cfg, progress=progress, force=force)
        with _lock:
            JOBS[jid]["status"] = "done"
            JOBS[jid]["results"] = results
        _push(jid, {"stage": "job_done", "message": "Job complete"})
    except Exception as e:  # surface failures to the UI
        with _lock:
            JOBS[jid]["status"] = "error"
            JOBS[jid]["error"] = str(e)
        _push(jid, {"stage": "job_error", "message": str(e)})


# ===================== Live Link =====================
# Lets an external Claude Code session drive this app over the public internet:
# the browser polls a relay channel for commands and reports its state back.
# The channel code (generated in the browser) is the capability secret.
#
# TODO: swap Map for Redis when scaling past 1 Railway replica

LIVE_MAX_CHANNELS = 64          # most channels kept in memory at once
LIVE_MAX_COMMANDS = 256         # ring-buffer cap of commands kept per channel
LIVE_MAX_STATE_BYTES = 2 * 1024 * 1024   # ~2MB reported-state cap
LIVE_TTL = 2 * 60 * 60          # channels expire after 2h of inactivity
LIVE_RATE_WINDOW = 10           # per-IP rate-limit window (seconds)
LIVE_RATE_MAX = 120             # max requests per IP per window

_live_lock = threading.Lock()
_live_channels: dict[str, dict] = {}      # channel -> {commands, nextSeq, state, touchedAt}
_live_rate: dict[str, list] = {}          # ip -> [request timestamps]

# Allowed values for validated commands.
LIVE_VIEWS = {"home", "scrape", "watch", "memory"}
LIVE_PROFILE_FIELDS = {"brand_name", "what_we_do", "niche", "relevance"}


def _live_sweep(now: float) -> None:
    """Evict expired channels, then oldest channels past the cap. Store-layer only."""
    for k in [k for k, v in _live_channels.items() if now - v["touchedAt"] > LIVE_TTL]:
        del _live_channels[k]
    while len(_live_channels) > LIVE_MAX_CHANNELS:
        oldest = min(_live_channels, key=lambda k: _live_channels[k]["touchedAt"])
        del _live_channels[oldest]
    # prune stale rate buckets so the IP map can't grow unbounded
    for ip in [ip for ip, ts in _live_rate.items() if not ts or ts[-1] < now - LIVE_RATE_WINDOW]:
        del _live_rate[ip]


def _live_rate_ok(ip: str, now: float) -> bool:
    bucket = _live_rate.setdefault(ip, [])
    cutoff = now - LIVE_RATE_WINDOW
    while bucket and bucket[0] < cutoff:
        bucket.pop(0)
    if len(bucket) >= LIVE_RATE_MAX:
        return False
    bucket.append(now)
    return True


# getChannel / setChannel: the ONLY place channel state is read/written, so the
# in-memory Map can later be swapped for Redis without touching route logic.
def get_channel(channel: str, now: float, create: bool = False) -> dict | None:
    ch = _live_channels.get(channel)
    if ch is None and create:
        ch = {"commands": [], "nextSeq": 1, "state": None, "touchedAt": now}
        _live_channels[channel] = ch
    return ch


def set_channel(channel: str, ch: dict, now: float) -> None:
    ch["touchedAt"] = now
    _live_channels[channel] = ch


def parse_live_command(cmd) -> dict:
    """Whitelist + validate a command. Raises ValueError on anything unknown.

    This is the security boundary: Claude can only ever push these enumerated
    actions with validated args — never arbitrary code. (a.k.a. parseLiveCommand)
    """
    if not isinstance(cmd, dict):
        raise ValueError("command must be an object")
    action = cmd.get("action")
    if not isinstance(action, str):
        raise ValueError("missing 'action'")

    def _str(key, maxlen, required=True):
        v = cmd.get(key)
        if v is None and not required:
            return None
        if not isinstance(v, str) or not v.strip():
            raise ValueError(f"'{key}' must be a non-empty string")
        if len(v) > maxlen:
            raise ValueError(f"'{key}' too long (max {maxlen})")
        return v

    def _int(key, lo, hi):
        v = cmd.get(key)
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError(f"'{key}' must be an integer")
        if not (lo <= v <= hi):
            raise ValueError(f"'{key}' out of range {lo}..{hi}")
        return v

    if action == "setView":
        view = cmd.get("view")
        if view not in LIVE_VIEWS:
            raise ValueError(f"'view' must be one of {sorted(LIVE_VIEWS)}")
        return {"action": action, "view": view}
    if action == "addTarget":
        return {"action": action, "username": _str("username", 64)}
    if action == "removeTarget":
        return {"action": action, "username": _str("username", 64)}
    if action == "clearTargets":
        return {"action": action}
    if action == "setLookback":
        days = cmd.get("days")
        if days not in (30, 60, 90):
            raise ValueError("'days' must be 30, 60 or 90")
        return {"action": action, "days": days}
    if action == "setTopN":
        return {"action": action, "n": _int("n", 3, 12)}
    if action == "setForce":
        v = cmd.get("value")
        if not isinstance(v, bool):
            raise ValueError("'value' must be a boolean")
        return {"action": action, "value": v}
    if action == "startRun":
        return {"action": action}
    if action == "addWatch":
        return {"action": action, "username": _str("username", 64),
                "note": _str("note", 280, required=False) or ""}
    if action == "removeWatch":
        return {"action": action, "id": _int("id", 1, 2_000_000_000)}
    if action == "scrapeAllWatched":
        return {"action": action}
    if action == "setProfile":
        field = cmd.get("field")
        if field not in LIVE_PROFILE_FIELDS:
            raise ValueError(f"'field' must be one of {sorted(LIVE_PROFILE_FIELDS)}")
        v = cmd.get("value")
        if not isinstance(v, str) or len(v) > 2000:
            raise ValueError("'value' must be a string <= 2000 chars")
        return {"action": action, "field": field, "value": v}
    if action == "saveProfile":
        return {"action": action}
    if action == "openScrape":
        return {"action": action, "id": _int("id", 1, 2_000_000_000)}
    if action == "openScrapeByUsername":
        return {"action": action, "username": _str("username", 64)}
    if action == "closeViewer":
        return {"action": action}
    if action == "ask":
        return {"action": action, "text": _str("text", 2000)}
    if action == "clearChat":
        return {"action": action}
    if action == "resetRun":
        return {"action": action}

    raise ValueError(f"unknown action '{action}'")


# ----------------------- API -----------------------
@app.get("/api/profile")
def api_get_profile():
    return db.get_profile()


@app.post("/api/profile")
async def api_save_profile(req: Request):
    return db.save_profile(await req.json())


@app.get("/api/watchlist")
def api_watchlist():
    return db.list_watchlist()


@app.post("/api/watchlist")
async def api_add_watch(req: Request):
    body = await req.json()
    return db.add_watch(body.get("username", ""), body.get("note", ""))


@app.delete("/api/watchlist/{watch_id}")
def api_remove_watch(watch_id: int):
    db.remove_watch(watch_id)
    return {"ok": True}


@app.get("/api/scrapes")
def api_scrapes():
    return db.list_scrapes()


@app.get("/api/scrapes/{scrape_id}")
def api_scrape(scrape_id: int):
    s = db.get_scrape(scrape_id)
    return s or JSONResponse({"error": "not found"}, status_code=404)


@app.get("/api/stats")
def api_stats():
    return db.stats()


@app.post("/api/chat")
async def api_chat(req: Request):
    body = await req.json()
    messages = body.get("messages") or []
    scrape_id = body.get("scrape_id")
    if not messages:
        return JSONResponse({"error": "no messages"}, status_code=400)
    reply = chat_module.chat(messages, scrape_id=int(scrape_id) if scrape_id else None)
    return {"role": "assistant", "content": reply}


@app.post("/api/jobs")
async def api_start_job(req: Request):
    body = await req.json()
    usernames = body.get("usernames") or []
    usernames = [u.lstrip("@").strip() for u in usernames if u and u.strip()]
    if not usernames:
        return JSONResponse({"error": "no usernames"}, status_code=400)
    cfg = build_cfg(body.get("lookback_days"), body.get("top_n"))
    force = bool(body.get("force"))
    jid = _new_job(usernames, cfg)
    threading.Thread(target=_run_job, args=(jid, usernames, cfg, force), daemon=True).start()
    return {"job_id": jid}


@app.get("/api/jobs/{jid}")
def api_job(jid: str):
    with _lock:
        j = JOBS.get(jid)
        return j or JSONResponse({"error": "not found"}, status_code=404)


@app.get("/api/jobs/{jid}/stream")
async def api_job_stream(jid: str, request: Request):
    """Server-Sent Events: stream progress events as they happen."""
    async def gen():
        last = 0
        while True:
            if await request.is_disconnected():
                break
            with _lock:
                j = JOBS.get(jid)
                if not j:
                    yield f"data: {json.dumps({'stage':'error','message':'unknown job'})}\n\n"
                    break
                new = [e for e in j["events"] if e["seq"] > last]
                status = j["status"]
            for e in new:
                last = e["seq"]
                yield f"data: {json.dumps(e)}\n\n"
            if status != "running" and not new:
                yield f"data: {json.dumps({'stage':'_end','status':status})}\n\n"
                break
            import asyncio
            await asyncio.sleep(0.25)
    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/api/live-link")
async def api_live_link_post(req: Request):
    """Push a command, or report state, onto a channel.

    Body: {channel, push: <command>}  -> validate + enqueue, return {ok, seq}
          {channel, state: <blob>}    -> store latest reported state, return {ok}
    """
    now = time.time()
    ip = req.client.host if req.client else "?"
    with _live_lock:
        if not _live_rate_ok(ip, now):
            return JSONResponse({"error": "rate limited"}, status_code=429)
        _live_sweep(now)

    try:
        body = await req.json()
    except Exception:
        return JSONResponse({"error": "invalid json"}, status_code=400)
    channel = body.get("channel")
    if not isinstance(channel, str) or not (8 <= len(channel) <= 128):
        return JSONResponse({"error": "bad channel"}, status_code=400)

    if "push" in body:
        try:
            cmd = parse_live_command(body["push"])
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        with _live_lock:
            ch = get_channel(channel, now, create=True)
            seq = ch["nextSeq"]
            ch["nextSeq"] += 1
            ch["commands"].append({"seq": seq, "cmd": cmd})
            if len(ch["commands"]) > LIVE_MAX_COMMANDS:    # ring buffer: keep newest
                ch["commands"] = ch["commands"][-LIVE_MAX_COMMANDS:]
            set_channel(channel, ch, now)
        return {"ok": True, "seq": seq}

    if "state" in body:
        state = body["state"]
        try:
            blob = json.dumps(state)
        except (TypeError, ValueError):
            return JSONResponse({"error": "state not serializable"}, status_code=400)
        if len(blob.encode("utf-8")) > LIVE_MAX_STATE_BYTES:
            return JSONResponse({"error": "state too large"}, status_code=413)
        with _live_lock:
            ch = get_channel(channel, now, create=True)
            ch["state"] = state
            set_channel(channel, ch, now)
        return {"ok": True}

    return JSONResponse({"error": "expected 'push' or 'state'"}, status_code=400)


@app.get("/api/live-link")
def api_live_link_get(request: Request, channel: str = "", after: int = -1, state: int = 0):
    """Read commands (?after=N) or the latest reported state (?state=1)."""
    now = time.time()
    ip = request.client.host if request.client else "?"
    with _live_lock:
        if not _live_rate_ok(ip, now):
            return JSONResponse({"error": "rate limited"}, status_code=429)
        _live_sweep(now)
        if not (8 <= len(channel) <= 128):
            return JSONResponse({"error": "bad channel"}, status_code=400)
        ch = get_channel(channel, now, create=False)
        if ch is None:                                     # unknown -> empty, latest 0
            return {"state": None, "latest": 0} if state else {"commands": [], "latest": 0}
        latest = ch["nextSeq"] - 1
        set_channel(channel, ch, now)                      # touch to keep alive
        if state:
            return {"state": ch["state"], "latest": latest}
        cmds = [c for c in ch["commands"] if c["seq"] > after]
        return {"commands": cmds, "latest": latest}


# ----------------------- static + frontend -----------------------
# Serve generated artifacts (videos, frames, dashboards) for the iframe viewer.
app.mount("/output", StaticFiles(directory=str(OUTPUT_DIR)), name="output")
app.mount("/static", StaticFiles(directory=str(WEB)), name="static")


@app.get("/")
def index():
    return FileResponse(str(WEB / "index.html"))
