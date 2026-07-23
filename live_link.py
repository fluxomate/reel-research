#!/usr/bin/env python3
"""Tiny Live Link client for an external Claude Code session.

Usage:
    python live_link.py state <CODE>
    python live_link.py push  <CODE> <action> [key=value ...]

Examples:
    python live_link.py state aB3...xyz
    python live_link.py push  aB3...xyz addTarget username=hormozi
    python live_link.py push  aB3...xyz setTopN n=6
    python live_link.py push  aB3...xyz setForce value=true

Env overrides:
    LIVE_URL   base URL  (default: the Railway deployment)
    LIVE_AUTH  user:pass for HTTP basic auth ("" or unset to disable)
"""
import json
import os
import sys
import urllib.request

URL = os.getenv("LIVE_URL", "https://web-production-fa4fe.up.railway.app").rstrip("/")
AUTH = os.getenv("LIVE_AUTH", "")


def _headers():
    h = {"content-type": "application/json"}
    if AUTH:
        import base64
        h["authorization"] = "Basic " + base64.b64encode(AUTH.encode()).decode()
    return h


def _coerce(v: str):
    """Turn "true"/"6"/"hello" CLI values into bool/int/str."""
    if v in ("true", "false"):
        return v == "true"
    try:
        return int(v)
    except ValueError:
        return v


def _request(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(URL + path, data=data, headers=_headers(), method=method)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def main():
    args = sys.argv[1:]
    if len(args) < 2:
        print(__doc__)
        sys.exit(1)
    op, code = args[0], args[1]

    if op == "state":
        status, out = _request("GET", f"/api/live-link?channel={code}&state=1")
    elif op == "push":
        if len(args) < 3:
            print("push needs an <action>")
            sys.exit(1)
        cmd = {"action": args[2]}
        for pair in args[3:]:
            k, _, v = pair.partition("=")
            cmd[k] = _coerce(v)
        status, out = _request("POST", "/api/live-link", {"channel": code, "push": cmd})
    else:
        print(f"unknown op '{op}' (use 'state' or 'push')")
        sys.exit(1)

    print(f"HTTP {status}")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
