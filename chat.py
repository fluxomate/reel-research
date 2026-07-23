"""Chat with Claude, grounded in the researcher's profile + scrape data.

Uses the official Anthropic SDK. Two context modes:
  - General: knowledge of profile + summaries of all stored scrapes.
  - Scrape-specific: deep context for one scrape (transcripts, hooks, patterns).

Video analysis lives in analyze.py and still uses Gemini — Claude does the chat,
Gemini does the video.
"""
from __future__ import annotations

import json
import os

import anthropic

import db
from common import OUTPUT_DIR, slug


# claude-opus-4-8 is the current most-capable model (per anthropic skill).
DEFAULT_MODEL = "claude-opus-4-8"


def _client() -> anthropic.Anthropic:
    if not os.getenv("ANTHROPIC_API_KEY"):
        raise SystemExit(
            "\n[!] Missing ANTHROPIC_API_KEY. Add it to .env and restart the app.\n"
        )
    return anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env


def _load_analyses(username: str) -> list[dict]:
    """Read cached Gemini analyses for a username, sorted by shortCode."""
    adir = OUTPUT_DIR / slug(username) / "analysis"
    if not adir.exists():
        return []
    out = []
    for f in sorted(adir.glob("*.json")):
        try:
            out.append({"shortCode": f.stem, **json.loads(f.read_text(encoding="utf-8"))})
        except Exception:
            continue
    return out


def _profile_block() -> str:
    p = db.get_profile()
    parts = []
    if p.get("brand_name"):
        parts.append(f"- Brand: {p['brand_name']}")
    if p.get("what_we_do"):
        parts.append(f"- What we do: {p['what_we_do']}")
    if p.get("niche"):
        parts.append(f"- Niche: {p['niche']}")
    if p.get("relevance"):
        parts.append(f"- What's relevant to us: {p['relevance']}")
    if not parts:
        return "(No brand/memory profile filled in yet — answer from general knowledge.)"
    return "\n".join(parts)


def _scrape_context(scrape_id: int) -> str:
    s = db.get_scrape(scrape_id)
    if not s:
        return ""
    lines = [
        f"You're answering questions about a scrape the user ran of "
        f"@{s['username']}'s top {s.get('reels_analyzed', 0)} reels from the last "
        f"{s.get('lookback_days')} days."
    ]
    patterns = s.get("patterns")
    if patterns:
        lines.append("\n## What's working — cross-video patterns")
        if patterns.get("headline"):
            lines.append(f"TL;DR: {patterns['headline']}")
        if patterns.get("hook_styles"):
            lines.append("Hook styles: " + "; ".join(
                f"{h.get('name', '')} — {h.get('description', '')}"
                for h in patterns["hook_styles"]
            ))
        if patterns.get("engagement_drivers"):
            lines.append("Engagement drivers: " + "; ".join(patterns["engagement_drivers"]))
        if patterns.get("takeaways"):
            lines.append("Actionable takeaways: " + "; ".join(
                f"{t.get('title', '')} ({t.get('how_to_apply', '')})"
                for t in patterns["takeaways"]
            ))

    analyses = _load_analyses(s["username"])
    if analyses:
        lines.append("\n## Per-reel analyses")
        meta = {x.get("shortCode"): x for x in (s.get("top_summary") or [])}
        for a in analyses:
            m = meta.get(a["shortCode"], {})
            lines.append(
                f"\n### @{s['username']} reel {a['shortCode']} — "
                f"{m.get('views', 0):,} views · {m.get('rate', 0):.2%} eng."
            )
            lines.append(f"Hook (spoken): {a.get('hook_spoken', '')}")
            lines.append(f"Hook (visual): {a.get('hook_visual', '')}")
            if a.get("topics"):
                lines.append(f"Topics: {', '.join(a['topics'])}")
            lines.append(f"Why it performed: {a.get('why_it_performed', '')}")
            tx = (a.get("transcript") or "").strip()
            if tx and tx != "[no speech]":
                lines.append(f"Transcript (truncated): {tx[:900]}")
    return "\n".join(lines)


def _general_context() -> str:
    scrapes = db.list_scrapes(limit=50)
    if not scrapes:
        return "The user hasn't run any scrapes yet."
    lines = ["The user has the following scrapes saved:"]
    for s in scrapes:
        top = (s.get("top_summary") or [])
        hook = top[0].get("hook", "") if top else ""
        lines.append(
            f"- @{s['username']} · {s.get('reels_analyzed', 0)} reels · "
            f"top hook: \"{hook[:120]}\""
        )
        p = s.get("patterns")
        if p and p.get("headline"):
            lines.append(f"   ↳ TL;DR: {p['headline']}")
    return "\n".join(lines)


def chat(
    messages: list[dict],
    scrape_id: int | None = None,
    model: str = DEFAULT_MODEL,
) -> str:
    """messages = [{role: 'user'|'assistant', content: '...'}]  →  assistant text"""
    if scrape_id:
        context = _scrape_context(scrape_id)
    else:
        context = _general_context()

    system = (
        "You are a sharp content strategy advisor helping the user research short-form "
        "video content (Instagram Reels). Be specific and concrete. Cite individual "
        "reels by handle and short code when relevant. Keep answers tight — short "
        "paragraphs, bullet points where they help, no fluff or hedging.\n\n"
        "## The user's brand & niche (their MEMORY):\n"
        f"{_profile_block()}\n\n"
        "## Research context (use this to answer):\n"
        f"{context}"
    )

    # Anthropic uses {role, content} just like the chat history we already keep.
    api_messages = [
        {"role": m["role"], "content": m.get("content", "")}
        for m in messages
        if m.get("role") in ("user", "assistant")
    ]
    if not api_messages or api_messages[0]["role"] != "user":
        return "_Chat error: first message must be from the user._"

    client = _client()
    try:
        resp = client.messages.create(
            model=model,
            max_tokens=2048,
            system=system,
            messages=api_messages,
            thinking={"type": "adaptive"},  # let Claude decide how much to think
        )
        # Skip any thinking blocks; collect the text blocks.
        chunks = [b.text for b in resp.content if getattr(b, "type", "") == "text"]
        return "".join(chunks).strip() or "_(no reply)_"
    except anthropic.AuthenticationError:
        return "_Chat error: ANTHROPIC_API_KEY is invalid._"
    except anthropic.RateLimitError:
        return "_Chat error: rate limited by Anthropic — try again in a moment._"
    except Exception as e:
        return f"_Chat error: {e}_"
