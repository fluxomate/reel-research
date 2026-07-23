"""Step 5: build a self-contained HTML dashboard per account.

Clean, scannable layout:
  - sticky header with quick nav between reels
  - per reel: embedded video + the HOOK up top (the hero) + clean metric pills
  - "why it performed" + topic tags
  - scene-by-scene as a horizontal FILMSTRIP of real extracted frames
    (collapsed by default) so you can scrub and verify the AI reading
  - full transcript (collapsed)

The frames are pulled from the actual video so you can confirm Gemini's
breakdown matches reality.
"""
from __future__ import annotations

import html
from pathlib import Path

from common import account_dir, slug
from frames import extract_scene_frames


def _esc(x) -> str:
    return html.escape(str(x if x is not None else ""))


def _fmt(n) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return str(n)
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)


def _full(n) -> str:
    try:
        return f"{int(n):,}"
    except (TypeError, ValueError):
        return str(n)


CSS = """
:root{--bg:#0b0f17;--card:#141a24;--card2:#1b2330;--line:#283041;--txt:#e8eef6;
--muted:#93a0b3;--accent:#6aa6ff;--good:#42c97a;--warn:#e2b33c;--pink:#ff7ec0;--hero:#7c5cff}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--txt);
font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;line-height:1.55}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.topbar{position:sticky;top:0;z-index:20;background:rgba(11,15,23,.85);
backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
.topbar .inner{max-width:1080px;margin:0 auto;padding:12px 20px;display:flex;
align-items:center;gap:14px;flex-wrap:wrap}
.topbar h1{font-size:19px;margin:0}
.topbar .nav{display:flex;gap:6px;flex-wrap:wrap;margin-left:auto}
.topbar .nav a{font-size:12px;background:var(--card2);border:1px solid var(--line);
border-radius:20px;padding:4px 11px;color:var(--muted)}
.topbar .nav a:hover{color:var(--txt);text-decoration:none;border-color:var(--accent)}
.wrap{max-width:1080px;margin:0 auto;padding:26px 20px 90px}
.sub{color:var(--muted);font-size:14px;margin:-4px 0 22px}
details.method{background:var(--card);border:1px solid var(--line);border-radius:12px;
padding:14px 18px;margin-bottom:26px;font-size:13.5px;color:var(--muted)}
details.method summary{cursor:pointer;color:var(--txt);font-weight:600;font-size:14px}
details.method code{background:#0a0f1a;padding:2px 6px;border-radius:5px;color:var(--pink)}
details.method p{margin:10px 0 0}

.card{background:var(--card);border:1px solid var(--line);border-radius:18px;
margin-bottom:30px;overflow:hidden;scroll-margin-top:70px}
.head{display:flex;align-items:center;gap:12px;padding:16px 20px;border-bottom:1px solid var(--line)}
.rank{background:linear-gradient(135deg,var(--hero),var(--accent));color:#fff;font-weight:800;
border-radius:11px;min-width:34px;height:34px;display:flex;align-items:center;justify-content:center;font-size:15px}
.head .big-rate{margin-left:auto;text-align:right}
.head .big-rate b{font-size:22px;color:var(--good);display:block;line-height:1}
.head .big-rate span{font-size:11px;color:var(--muted)}
.head .open{font-size:13px}

.body{display:flex;gap:22px;padding:20px}
.vid{flex:0 0 250px}
.vid video{width:250px;border-radius:14px;background:#000;display:block;aspect-ratio:9/16;object-fit:cover}
.right{flex:1;min-width:0}

.hook{background:linear-gradient(180deg,rgba(124,92,255,.14),rgba(124,92,255,.04));
border:1px solid rgba(124,92,255,.35);border-radius:14px;padding:14px 16px;margin-bottom:14px}
.hook .h-lbl{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--pink);font-weight:700}
.hook .row{margin-top:8px}.hook .row+.row{margin-top:10px;padding-top:10px;border-top:1px solid var(--line)}
.hook .k{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.05em}
.hook .v{font-size:15px;margin-top:2px}

.pills{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px}
.pill{background:var(--card2);border:1px solid var(--line);border-radius:11px;padding:7px 13px;text-align:center}
.pill b{display:block;font-size:16px}.pill span{font-size:11px;color:var(--muted)}
.pill.rate b{color:var(--good)}
.caption{color:var(--muted);font-style:italic;font-size:13.5px;margin-bottom:6px}
.calc{font-size:11.5px;color:var(--muted);background:#0a0f1a;border:1px dashed var(--line);
border-radius:9px;padding:8px 11px}

.why{background:rgba(66,201,122,.08);border-left:3px solid var(--good);border-radius:10px;
padding:12px 16px;margin:0 20px 14px;font-size:14px}
.why .lbl{font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--good);display:block;margin-bottom:4px;font-weight:700}
.editing{margin:0 20px 12px;font-size:13px;color:var(--muted)}.editing b{color:var(--txt)}
.tags{margin:0 20px 14px}
.tag{display:inline-block;background:#172338;color:var(--accent);border-radius:20px;padding:3px 11px;font-size:12px;margin:3px 4px 3px 0}

details.block{margin:0 20px 14px;border:1px solid var(--line);border-radius:12px;overflow:hidden;background:var(--card2)}
details.block>summary{cursor:pointer;list-style:none;padding:12px 16px;font-size:14px;font-weight:600;display:flex;align-items:center;gap:8px}
details.block>summary::-webkit-details-marker{display:none}
details.block>summary::before{content:'▸';color:var(--accent);transition:.15s}
details.block[open]>summary::before{transform:rotate(90deg)}
details.block .count{margin-left:auto;font-weight:400;color:var(--muted);font-size:12px}

.filmstrip{display:flex;gap:12px;overflow-x:auto;padding:4px 16px 18px;scroll-snap-type:x mandatory}
.filmstrip::-webkit-scrollbar{height:9px}.filmstrip::-webkit-scrollbar-thumb{background:var(--line);border-radius:6px}
.frame{flex:0 0 158px;scroll-snap-align:start;background:var(--card);border:1px solid var(--line);border-radius:11px;overflow:hidden}
.frame .imgwrap{position:relative}
.frame img{width:158px;aspect-ratio:9/16;object-fit:cover;display:block;background:#000}
.frame .noimg{width:158px;aspect-ratio:9/16;display:flex;align-items:center;justify-content:center;color:var(--muted);font-size:11px;background:#0a0f1a}
.frame .ts{position:absolute;top:6px;left:6px;background:rgba(0,0,0,.72);color:#fff;font-size:11px;font-weight:700;padding:2px 7px;border-radius:6px}
.frame .body{padding:8px 10px}
.frame .desc{font-size:11.5px}
.frame .ost{font-size:11px;color:var(--warn);margin-top:5px}
.hint{font-size:12px;color:var(--muted);padding:0 16px 8px}

details.block pre{white-space:pre-wrap;background:#0a0f1a;border-top:1px solid var(--line);
padding:14px 16px;font-size:13px;margin:0;color:#cdd9e5}

.patterns{margin-bottom:30px}
.patterns h2{margin:0 0 14px;font-size:22px}
.pat-tldr{background:linear-gradient(120deg,rgba(124,92,255,.18),rgba(55,230,201,.10));
border:1px solid rgba(124,92,255,.4);border-radius:16px;padding:18px 22px;margin-bottom:18px;
font-size:16px;line-height:1.55}
.pat-tldr .lbl{font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--pink);
font-weight:700;display:block;margin-bottom:6px}
.pat-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px;margin-bottom:18px}
.pat-card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px}
.pat-card .hd{display:flex;align-items:center;gap:9px;margin-bottom:12px;font-size:13px;
letter-spacing:.05em;text-transform:uppercase;color:var(--muted);font-weight:700}
.pat-card .hd .em{font-size:18px}
.pat-card ul{margin:0;padding:0;list-style:none}
.pat-card li{padding:6px 0;font-size:14px;border-top:1px solid var(--line)}
.pat-card li:first-child{border-top:none;padding-top:0}
.pat-card li b{display:block;color:#fff;margin-bottom:2px}
.pat-card li .ex{font-size:12.5px;color:var(--muted);font-style:italic;margin-top:3px}
.pat-chips{display:flex;flex-wrap:wrap;gap:7px}
.pat-chips span{background:#172338;color:var(--accent);border-radius:20px;padding:4px 11px;font-size:12.5px}
.takeaways{margin-top:6px}
.takeaway{display:flex;gap:14px;background:var(--card);border:1px solid var(--line);
border-radius:14px;padding:16px 18px;margin-bottom:10px}
.takeaway .num{flex:0 0 32px;height:32px;border-radius:9px;display:grid;place-items:center;
font-weight:800;color:#0a0a16;background:linear-gradient(120deg,#37e6c9,#7c5cff);font-size:14px}
.takeaway .ttl{font-weight:700;font-size:15px;margin-bottom:4px}
.takeaway .why{font-size:13.5px;color:var(--muted);margin-bottom:6px}
.takeaway .how{font-size:13.5px;background:rgba(62,230,134,.08);border-left:2px solid var(--good);
padding:7px 11px;border-radius:8px}
.takeaway .how::before{content:"DO THIS ";font-size:10.5px;letter-spacing:.1em;color:var(--good);font-weight:700;margin-right:4px}
"""


def _render_patterns(p: dict) -> str:
    """Render structured patterns into a scannable card layout."""
    if not p or not isinstance(p, dict):
        return ""

    headline = p.get("headline", "")
    hook_styles = p.get("hook_styles", []) or []
    formats = p.get("formats", []) or []
    topics = p.get("topics", []) or []
    editing = p.get("editing", []) or []
    drivers = p.get("engagement_drivers", []) or []
    takeaways = p.get("takeaways", []) or []

    parts = ['<section class="patterns"><h2>🔁 What\'s working</h2>']
    if headline:
        parts.append(
            f'<div class="pat-tldr"><span class="lbl">TL;DR</span>{_esc(headline)}</div>'
        )

    # Three-column insight grid: hooks (the biggest), formats, editing
    grid = []
    if hook_styles:
        items = []
        for h in hook_styles:
            ex = h.get("example", "")
            ex_html = f'<div class="ex">↳ {_esc(ex)}</div>' if ex else ""
            items.append(
                f'<li><b>{_esc(h.get("name",""))}</b>'
                f'{_esc(h.get("description",""))}{ex_html}</li>'
            )
        grid.append(
            '<div class="pat-card"><div class="hd"><span class="em">🎣</span> Hook styles</div>'
            f'<ul>{"".join(items)}</ul></div>'
        )
    if formats:
        lis = "".join(f'<li>{_esc(x)}</li>' for x in formats)
        grid.append(
            f'<div class="pat-card"><div class="hd"><span class="em">🎞️</span> Formats</div><ul>{lis}</ul></div>'
        )
    if editing:
        lis = "".join(f'<li>{_esc(x)}</li>' for x in editing)
        grid.append(
            f'<div class="pat-card"><div class="hd"><span class="em">✂️</span> Editing</div><ul>{lis}</ul></div>'
        )
    if drivers:
        lis = "".join(f'<li>{_esc(x)}</li>' for x in drivers)
        grid.append(
            f'<div class="pat-card"><div class="hd"><span class="em">📈</span> What drives engagement</div><ul>{lis}</ul></div>'
        )
    if topics:
        chips = "".join(f'<span>{_esc(t)}</span>' for t in topics)
        grid.append(
            f'<div class="pat-card"><div class="hd"><span class="em">🏷️</span> Topics</div><div class="pat-chips">{chips}</div></div>'
        )
    if grid:
        parts.append(f'<div class="pat-grid">{"".join(grid)}</div>')

    # Numbered actionable takeaways
    if takeaways:
        parts.append('<div class="takeaways"><div class="hd" style="font-size:13px;letter-spacing:.05em;text-transform:uppercase;color:var(--muted);font-weight:700;margin:14px 0 10px">💡 Actionable takeaways</div>')
        for i, t in enumerate(takeaways, 1):
            parts.append(
                f'<div class="takeaway"><div class="num">{i}</div>'
                f'<div><div class="ttl">{_esc(t.get("title",""))}</div>'
                f'<div class="why">{_esc(t.get("why",""))}</div>'
                f'<div class="how">{_esc(t.get("how_to_apply",""))}</div></div></div>'
            )
        parts.append('</div>')

    parts.append('</section>')
    return "".join(parts)


def _filmstrip(scenes, frame_paths) -> str:
    cards = []
    for sc, fp in zip(scenes, frame_paths):
        if fp:
            img = (f'<div class="imgwrap"><img loading="lazy" src="{_esc(fp)}" alt="frame">'
                   f'<span class="ts">{_esc(getattr(sc,"timestamp",""))}</span></div>')
        else:
            img = (f'<div class="imgwrap"><div class="noimg">no frame</div>'
                   f'<span class="ts">{_esc(getattr(sc,"timestamp",""))}</span></div>')
        ost = (getattr(sc, "on_screen_text", "") or "").strip()
        ost_html = f'<div class="ost">📝 {_esc(ost)}</div>' if ost else ""
        cards.append(
            f'<div class="frame">{img}<div class="body">'
            f'<div class="desc">{_esc(getattr(sc,"visual",""))}</div>{ost_html}</div></div>'
        )
    return "\n".join(cards)


def _card(i: int, reel: dict, analysis, frame_paths, cfg) -> str:
    m = reel.get("_metrics", {})
    code = reel.get("shortCode", f"reel{i}")
    url = reel.get("url", "")
    caption = (reel.get("caption") or "").strip()
    sc = cfg["scoring"]
    likes, comments, views = m.get("likes", 0), m.get("comments", 0), m.get("views", 0)
    rate = m.get("engagement_rate", 0)
    calc = (
        f"rate = (likes + comments) / views = "
        f"({_full(likes)} + {_full(comments)}) / {_full(views)} = <b>{rate:.2%}</b> "
        f"&nbsp;·&nbsp; views = plays (videoPlayCount)"
    )
    video_html = f'<video controls preload="metadata" src="videos/{_esc(code)}.mp4"></video>'

    if analysis:
        hook = (
            f'<div class="hook"><div class="h-lbl">🎣 The Hook · first 3 seconds</div>'
            f'<div class="row"><div class="k">What they say</div>'
            f'<div class="v">{_esc(analysis.hook_spoken)}</div></div>'
            f'<div class="row"><div class="k">What you see</div>'
            f'<div class="v">{_esc(analysis.hook_visual)}</div></div></div>'
        )
        tags = "".join(f'<span class="tag">{_esc(t)}</span>' for t in (analysis.topics or []))
        why = (f'<div class="why"><span class="lbl">📈 Why it performed</span>'
               f'{_esc(analysis.why_it_performed)}</div>')
        editing = f'<div class="editing"><b>✂️ Editing:</b> {_esc(analysis.editing_style)}</div>'
        n = len(analysis.scenes)
        scenes_block = (
            f'<details class="block"><summary>🎬 Scene-by-scene breakdown'
            f'<span class="count">{n} frames · real vs. AI reading</span></summary>'
            f'<div class="hint">Scroll sideways — each frame is pulled from the actual video at that timestamp, next to what the AI read.</div>'
            f'<div class="filmstrip">{_filmstrip(analysis.scenes, frame_paths)}</div></details>'
        )
        transcript = (f'<details class="block"><summary>📝 Full transcript</summary>'
                      f'<pre>{_esc(analysis.transcript)}</pre></details>')
    else:
        hook = '<div class="why">Video analysis unavailable for this reel.</div>'
        tags = why = editing = scenes_block = transcript = ""

    return f"""
<div class="card" id="reel-{i}">
  <div class="head">
    <span class="rank">#{i}</span>
    <a class="open" href="{_esc(url)}" target="_blank">↗ open on Instagram</a>
    <div class="big-rate"><b>{rate:.2%}</b><span>engagement rate</span></div>
  </div>
  <div class="body">
    <div class="vid">{video_html}</div>
    <div class="right">
      {hook}
      <div class="pills">
        <div class="pill"><b>{_fmt(views)}</b><span>views</span></div>
        <div class="pill"><b>{_fmt(likes)}</b><span>likes</span></div>
        <div class="pill"><b>{_fmt(comments)}</b><span>comments</span></div>
        <div class="pill rate"><b>{rate:.2%}</b><span>eng. rate</span></div>
      </div>
      {f'<div class="caption">{_esc(caption[:240])}</div>' if caption else ''}
      <div class="calc">{calc}</div>
    </div>
  </div>
  {why}
  {editing}
  {f'<div class="tags">{tags}</div>' if tags else ''}
  {scenes_block}
  {transcript}
</div>"""


def render_dashboard(username: str, results: list[dict], patterns, cfg: dict) -> Path:
    adir = account_dir(username)
    frames_root = adir / "frames"

    cards, nav = [], []
    for i, r in enumerate(results, 1):
        reel, analysis = r["reel"], r["analysis"]
        code = reel.get("shortCode", f"reel{i}")
        frame_paths: list[str | None] = []
        if analysis and analysis.scenes:
            video = adir / "videos" / f"{code}.mp4"
            if video.exists():
                rels = extract_scene_frames(video, analysis.scenes, frames_root / code)
                frame_paths = [f"frames/{p}" if p else None for p in rels]
            else:
                frame_paths = [None] * len(analysis.scenes)
        cards.append(_card(i, reel, analysis, frame_paths, cfg))
        rate = reel.get("_metrics", {}).get("engagement_rate", 0)
        nav.append(f'<a href="#reel-{i}">#{i} · {rate:.1%}</a>')

    sc = cfg["scoring"]
    method = (
        f'<details class="method"><summary>How ranking & engagement are calculated</summary>'
        f'<p>Reels from the last <b>{cfg["lookback_days"]} days</b>, ranked by '
        f'<code>{sc["rank_by"]}</code>. Instagram only exposes likes, comments and views '
        f'for other accounts (saves &amp; shares are private to the owner). '
        f'<b>"Views" = plays</b> (Instagram\'s headline reel number, the <code>videoPlayCount</code> field).</p>'
        f'<p><code>engagement_score = likes×{sc["like_weight"]} + comments×{sc["comment_weight"]}</code><br>'
        f'<code>engagement_rate = (likes + comments) / views</code></p>'
        f'<p>Every reel below shows its exact numbers, and the scene strip shows a real '
        f'frame from the video beside each AI description so you can verify it.</p></details>'
    )

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>@{_esc(username)} — Reel Research</title><style>{CSS}</style></head>
<body>
<div class="topbar"><div class="inner">
  <h1>@{_esc(username)}</h1>
  <div class="nav">{''.join(nav)}</div>
</div></div>
<div class="wrap">
<div class="sub">Top {len(results)} reels · last {cfg['lookback_days']} days · ranked by {sc['rank_by']}</div>
{method}
{_render_patterns(patterns if isinstance(patterns, dict) else {"headline": str(patterns or "")})}
{''.join(cards)}
</div></body></html>"""

    out = adir / "dashboard.html"
    out.write_text(page, encoding="utf-8")
    return out


def build_index(accounts: list[str]) -> Path:
    from common import OUTPUT_DIR
    # List every account that has a dashboard, not just this run's.
    names = sorted({d.name for d in OUTPUT_DIR.iterdir()
                    if d.is_dir() and (d / "dashboard.html").exists()})
    items = [f'<li><a href="{n}/dashboard.html">@{_esc(n)}</a></li>' for n in names]
    page = f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reel Research</title><style>{CSS}</style></head><body><div class="wrap">
<h1>Reel Research Dashboards</h1>
<div class="patterns"><ul style="font-size:17px;line-height:2.1">{''.join(items)}</ul></div>
</div></body></html>"""
    out = OUTPUT_DIR / "index.html"
    out.write_text(page, encoding="utf-8")
    return out
