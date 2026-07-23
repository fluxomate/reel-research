"""Step 4: assemble a readable markdown report per account."""
from __future__ import annotations

from pathlib import Path

from common import account_dir


def _fmt_int(n: int) -> str:
    return f"{n:,}"


def _patterns_to_md(p) -> str:
    if isinstance(p, str):
        return p or "_No pattern summary._"
    if not isinstance(p, dict):
        return ""
    out: list[str] = []
    if p.get("headline"):
        out.append(f"_{p['headline']}_\n")
    if p.get("hook_styles"):
        out.append("\n### 🎣 Hook styles\n")
        for h in p["hook_styles"]:
            out.append(f"- **{h.get('name','')}** — {h.get('description','')}")
            if h.get("example"):
                out.append(f"  - _Example: {h['example']}_")
    if p.get("formats"):
        out.append("\n### 🎞️ Formats\n" + "\n".join(f"- {x}" for x in p["formats"]))
    if p.get("editing"):
        out.append("\n### ✂️ Editing\n" + "\n".join(f"- {x}" for x in p["editing"]))
    if p.get("engagement_drivers"):
        out.append("\n### 📈 Engagement drivers\n" + "\n".join(f"- {x}" for x in p["engagement_drivers"]))
    if p.get("topics"):
        out.append("\n### 🏷️ Topics\n" + ", ".join(p["topics"]))
    if p.get("takeaways"):
        out.append("\n### 💡 Actionable takeaways\n")
        for i, t in enumerate(p["takeaways"], 1):
            out.append(f"**{i}. {t.get('title','')}**")
            out.append(f"   - Why: {t.get('why','')}")
            out.append(f"   - Do this: {t.get('how_to_apply','')}")
    return "\n".join(out)


def render_report(username: str, results: list[dict], patterns, cfg: dict) -> Path:
    lines: list[str] = []
    lines.append(f"# @{username} — Top Performing Reels")
    lines.append("")
    lines.append(
        f"_Window: last {cfg['lookback_days']} days · ranked by "
        f"`{cfg['scoring']['rank_by']}` · top {cfg['top_n']}_"
    )
    lines.append("")

    # --- Ranking table -----------------------------------------------------
    lines.append("## Leaderboard")
    lines.append("")
    lines.append("| # | Reel | Likes | Comments | Views | Eng. rate |")
    lines.append("|---|------|-------|----------|-------|-----------|")
    for i, r in enumerate(results, 1):
        m = r["reel"].get("_metrics", {})
        url = r["reel"].get("url", "")
        lines.append(
            f"| {i} | [link]({url}) | {_fmt_int(m.get('likes', 0))} | "
            f"{_fmt_int(m.get('comments', 0))} | {_fmt_int(m.get('views', 0))} | "
            f"{m.get('engagement_rate', 0):.2%} |"
        )
    lines.append("")

    # --- Cross-video patterns ---------------------------------------------
    lines.append("## What's Working")
    lines.append("")
    lines.append(_patterns_to_md(patterns))
    lines.append("")

    # --- Per-video deep dives ---------------------------------------------
    lines.append("## Deep Dives")
    lines.append("")
    for i, r in enumerate(results, 1):
        reel = r["reel"]
        a = r["analysis"]
        m = reel.get("_metrics", {})
        url = reel.get("url", "")
        lines.append(f"### {i}. {reel.get('shortCode', '')}  ·  [open]({url})")
        lines.append("")
        lines.append(
            f"**{_fmt_int(m.get('likes', 0))} likes · "
            f"{_fmt_int(m.get('comments', 0))} comments · "
            f"{_fmt_int(m.get('views', 0))} views · "
            f"{m.get('engagement_rate', 0):.2%} eng. rate**"
        )
        lines.append("")
        caption = (reel.get("caption") or "").strip()
        if caption:
            lines.append(f"> {caption[:500]}")
            lines.append("")

        if not a:
            lines.append("_Video analysis unavailable for this reel._")
            lines.append("")
            continue

        lines.append(f"**🎣 Hook (spoken):** {a.hook_spoken}")
        lines.append("")
        lines.append(f"**👁 Hook (visual):** {a.hook_visual}")
        lines.append("")
        lines.append(f"**✂️ Editing style:** {a.editing_style}")
        lines.append("")
        lines.append(f"**📈 Why it performed:** {a.why_it_performed}")
        lines.append("")
        if a.topics:
            lines.append(f"**🏷 Topics:** {', '.join(a.topics)}")
            lines.append("")

        lines.append("<details><summary>📝 Transcript</summary>")
        lines.append("")
        lines.append("```")
        lines.append(a.transcript.strip())
        lines.append("```")
        lines.append("")
        lines.append("</details>")
        lines.append("")

        lines.append("<details><summary>🎬 Scene-by-scene breakdown</summary>")
        lines.append("")
        lines.append("| Time | Visual | On-screen text |")
        lines.append("|------|--------|----------------|")
        for s in a.scenes:
            visual = s.visual.replace("|", "\\|")
            ost = (s.on_screen_text or "").replace("|", "\\|")
            lines.append(f"| {s.timestamp} | {visual} | {ost} |")
        lines.append("")
        lines.append("</details>")
        lines.append("")
        lines.append("---")
        lines.append("")

    path = account_dir(username) / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
