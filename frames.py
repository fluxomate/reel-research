"""Extract real frames from a downloaded reel at each scene's timestamp.

These thumbnails are shown in the dashboard next to Gemini's scene description
so you can eyeball that the visual breakdown actually matches the video.
Requires ffmpeg on PATH.
"""
from __future__ import annotations

import subprocess
from pathlib import Path


def _to_seconds(token: str) -> float | None:
    token = token.strip()
    if not token:
        return None
    try:
        parts = [float(p) for p in token.split(":")]
    except ValueError:
        return None
    sec = 0.0
    for p in parts:
        sec = sec * 60 + p
    return sec


def scene_midpoint(timestamp: str) -> float | None:
    """'0:00-0:03' -> 1.5 ; '0:05' -> 5.0"""
    if "-" in timestamp:
        a, b = timestamp.split("-", 1)
        sa, sb = _to_seconds(a), _to_seconds(b)
        if sa is None:
            return None
        return (sa + sb) / 2 if sb is not None else sa
    return _to_seconds(timestamp)


def extract_frame(video: Path, seconds: float, out: Path, width: int = 360) -> bool:
    if out.exists() and out.stat().st_size > 0:
        return True
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", f"{max(seconds, 0):.2f}",
        "-i", str(video),
        "-frames:v", "1",
        "-vf", f"scale={width}:-1",
        "-q:v", "3",
        str(out),
    ]
    try:
        subprocess.run(cmd, check=True, timeout=60)
        return out.exists() and out.stat().st_size > 0
    except Exception as e:
        print(f"    [!] frame extract failed @ {seconds:.1f}s: {e}")
        return False


def extract_scene_frames(video: Path, scenes, out_dir: Path) -> list[str | None]:
    """Returns a relative frame path (or None) for each scene, in order."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rel: list[str | None] = []
    for i, scene in enumerate(scenes):
        secs = scene_midpoint(getattr(scene, "timestamp", "") or "")
        if secs is None:
            rel.append(None)
            continue
        out = out_dir / f"scene_{i:02d}.jpg"
        ok = extract_frame(video, secs, out)
        rel.append(f"{out_dir.name}/{out.name}" if ok else None)
    return rel
