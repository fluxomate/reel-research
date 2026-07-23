"""Step 3: download each top reel and send it to Gemini for a transcript +
frame-by-frame visual breakdown + hook analysis.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests
from google import genai
from google.genai import types
from pydantic import BaseModel

from common import account_dir, require_env, slug
from frames import extract_frame


# ---- Structured shape we ask Gemini to return -----------------------------
class Scene(BaseModel):
    timestamp: str          # e.g. "0:00-0:03"
    visual: str             # what's shown: setting, subject, action, camera
    on_screen_text: str     # any text overlay (or "")


class Analysis(BaseModel):
    transcript: str                 # full spoken transcript, timestamped
    hook_spoken: str                # first ~3s: what is SAID
    hook_visual: str                # first ~3s: what is SHOWN
    scenes: list[Scene]             # shot-by-shot visual breakdown
    editing_style: str              # pacing, cuts, b-roll, captions style
    topics: list[str]               # key topics/themes
    why_it_performed: str           # concrete reasons it likely did well


# ---- Structured "What's working" patterns (the post-scrape summary) -------
class PatternItem(BaseModel):
    name: str           # short label, 2-5 words
    description: str    # 1-2 sentence explanation
    example: str        # specific example pulled from the analyzed reels


class Takeaway(BaseModel):
    title: str          # short, action-flavored headline
    why: str            # why this matters / what pattern it reflects
    how_to_apply: str   # one concrete suggestion for the user's own content


class Patterns(BaseModel):
    headline: str                   # 1-2 sentence TL;DR of what this account does well
    hook_styles: list[PatternItem]  # 3-5 recurring hook formulas
    formats: list[str]              # short bullets on video format/structure
    topics: list[str]               # recurring themes
    editing: list[str]              # short bullets on editing technique
    engagement_drivers: list[str]   # 3-5 things consistently driving engagement
    takeaways: list[Takeaway]       # 3-5 brand-specific, actionable suggestions


ANALYSIS_PROMPT = """You are analyzing an Instagram Reel for competitor content research.
Watch the video carefully and produce:

1. transcript: the full spoken transcript with rough timestamps. If there is no
   speech, transcribe any narration/lyrics or write "[no speech]".
2. hook_spoken: exactly what is said in the first ~3 seconds.
3. hook_visual: exactly what is shown on screen in the first ~3 seconds (setting,
   subject, motion, text). The hook is the most important part.
4. scenes: a shot-by-shot visual breakdown across the whole video. For each scene
   give a timestamp range, what is visually shown, and any on-screen text overlay.
5. editing_style: pacing, cut frequency, b-roll usage, caption/subtitle style,
   music feel, aspect/framing.
6. topics: the key topics/themes.
7. why_it_performed: concrete, specific reasons this reel likely got high
   engagement (hook strength, relatability, payoff, controversy, value, etc.).

Be specific and concrete. This feeds content strategy decisions."""


def _client() -> genai.Client:
    return genai.Client(api_key=require_env("GEMINI_API_KEY"))


def download_video(reel: dict, dest: Path) -> Path | None:
    url = reel.get("videoUrl")
    if not url:
        return None
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    try:
        with requests.get(url, stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 16):
                    f.write(chunk)
        return dest
    except Exception as e:
        print(f"    [!] download failed: {e}")
        return None


def _profile_block(profile_context: str) -> str:
    if not profile_context or not profile_context.strip():
        return ""
    return (
        "\n\nRESEARCHER CONTEXT (tailor your analysis to this):\n"
        f"{profile_context.strip()}\n"
        "In 'why_it_performed', explicitly note how (or whether) this reel's "
        "approach is relevant to the researcher's own niche and goals above."
    )


def analyze_video(
    client: genai.Client, path: Path, model: str, profile_context: str = ""
) -> Analysis | None:
    """Upload the video, wait for processing, run structured analysis."""
    try:
        f = client.files.upload(file=path)
        while f.state and f.state.name == "PROCESSING":
            time.sleep(2)
            f = client.files.get(name=f.name)
        if f.state and f.state.name == "FAILED":
            print("    [!] Gemini failed to process the video")
            return None

        resp = client.models.generate_content(
            model=model,
            contents=[f, ANALYSIS_PROMPT + _profile_block(profile_context)],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=Analysis,
            ),
        )
        return resp.parsed
    except Exception as e:
        print(f"    [!] Gemini analysis error: {e}")
        return None


def analyze_top_reels(
    username: str,
    top_reels: list[dict],
    cfg: dict,
    force: bool = False,
    progress=None,
    profile_context: str = "",
) -> list[dict]:
    client = _client()
    model = cfg["gemini"]["model"]
    adir = account_dir(username)
    vdir = adir / "videos"
    cdir = adir / "analysis"
    cdir.mkdir(parents=True, exist_ok=True)
    n = len(top_reels)

    def emit(**kw):
        if progress:
            progress(**kw)

    results = []
    for i, reel in enumerate(top_reels, 1):
        code = reel.get("shortCode", f"reel{i}")
        cache = cdir / f"{code}.json"
        m = reel.get("_metrics", {})

        # Download video FIRST so we can extract a real thumbnail to show the UI.
        # Instagram CDN URLs (reel.displayUrl) don't reliably load from a browser
        # context, so we pull a real first-frame from the downloaded mp4.
        path = vdir / f"{code}.mp4"
        thumb_url = ""
        if download_video(reel, path):
            thumb_file = adir / "frames" / code / "thumb.jpg"
            if extract_frame(path, 0.5, thumb_file, width=320):
                thumb_url = f"/output/{slug(username)}/frames/{code}/thumb.jpg"

        emit(stage="analyze", index=i, total=n, shortCode=code,
             thumb=thumb_url, url=reel.get("url", ""),
             rate=m.get("engagement_rate", 0), views=m.get("views", 0),
             message=f"Analyzing reel {i}/{n}")

        # Reuse a cached analysis so dashboard rebuilds don't re-hit Gemini.
        if cache.exists() and not force:
            print(f"  [{i}/{n}] {code} [cached analysis]")
            analysis = Analysis.model_validate_json(cache.read_text(encoding="utf-8"))
            results.append({"reel": reel, "analysis": analysis})
            emit(stage="analyze_done", index=i, total=n, shortCode=code,
                 thumb=thumb_url, cached=True)
            continue

        print(f"  [{i}/{n}] analyzing {code} ...")
        if not path.exists():
            print("    [!] no video URL / download failed, skipping")
            results.append({"reel": reel, "analysis": None})
            continue

        analysis = analyze_video(client, path, model, profile_context)
        if analysis:
            cache.write_text(analysis.model_dump_json(indent=2), encoding="utf-8")
        results.append({"reel": reel, "analysis": analysis})
        emit(stage="analyze_done", index=i, total=n, shortCode=code,
             thumb=thumb_url, cached=False)
    return results


def summarize_patterns(
    username: str, results: list[dict], cfg: dict, profile_context: str = ""
) -> dict:
    """A second pass: have Gemini find cross-video patterns across the winners."""
    blobs = []
    for r in results:
        a: Analysis | None = r["analysis"]
        if not a:
            continue
        blobs.append(
            f"- Hook (spoken): {a.hook_spoken}\n  Hook (visual): {a.hook_visual}\n"
            f"  Topics: {', '.join(a.topics)}\n  Editing: {a.editing_style}\n"
            f"  Why it worked: {a.why_it_performed}"
        )
    if not blobs:
        return {"headline": "No analyzed videos to summarize.", "hook_styles": [],
                "formats": [], "topics": [], "editing": [],
                "engagement_drivers": [], "takeaways": []}

    ctx = ""
    if profile_context and profile_context.strip():
        ctx = (
            f"\n\nThe researcher's own brand/niche context:\n{profile_context.strip()}\n"
            "Frame the takeaways specifically for how THEY could apply these patterns "
            "to their own content.\n"
        )
    prompt = (
        f"You are analyzing the top-performing reels from @{username} to identify "
        f"recurring patterns the researcher can apply to their own content.\n\n"
        f"Produce a structured analysis with:\n"
        f"- headline: 1-2 sentence TL;DR of what this account does exceptionally well\n"
        f"- hook_styles: 3-5 recurring hook formulas (with name, description, real example from below)\n"
        f"- formats: 2-4 short bullets on video format/structure patterns\n"
        f"- topics: recurring themes/topics\n"
        f"- editing: 2-4 short bullets on editing techniques\n"
        f"- engagement_drivers: 3-5 things consistently driving engagement\n"
        f"- takeaways: 3-5 brand-specific, actionable suggestions for the researcher\n"
        f"Keep every field short and concrete. No fluff."
        f"{ctx}\n\nThe reels:\n\n" + "\n\n".join(blobs)
    )
    try:
        client = _client()
        resp = client.models.generate_content(
            model=cfg["gemini"]["model"],
            contents=[prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=Patterns,
            ),
        )
        if resp.parsed:
            return resp.parsed.model_dump()
        return {"headline": "Pattern summary returned no data.", "hook_styles": [],
                "formats": [], "topics": [], "editing": [],
                "engagement_drivers": [], "takeaways": []}
    except Exception as e:
        return {"headline": f"Pattern summary failed: {e}", "hook_styles": [],
                "formats": [], "topics": [], "editing": [],
                "engagement_drivers": [], "takeaways": []}
