"""Shared helpers: config loading, env, paths."""
from __future__ import annotations

import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent

# Where writable app data lives. Locally this is the project dir; on Railway
# (or any host) set DATA_DIR to a mounted persistent volume, e.g. /data, so the
# SQLite DB and generated output survive redeploys.
DATA_DIR = Path(os.getenv("DATA_DIR") or ROOT).resolve()
OUTPUT_DIR = DATA_DIR / "output"

load_dotenv(ROOT / ".env")


def load_config() -> dict:
    with open(ROOT / "config.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def require_env(name: str) -> str:
    val = os.getenv(name)
    if not val or val.startswith(("apify_api_xxx", "AIzaSyxxx")):
        raise SystemExit(
            f"\n[!] Missing {name}. Copy .env.example to .env and paste your real key.\n"
        )
    return val


def slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", text).strip("_").lower()


def account_dir(username: str) -> Path:
    d = OUTPUT_DIR / slug(username)
    (d / "videos").mkdir(parents=True, exist_ok=True)
    return d
