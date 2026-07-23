# Live Link — drive Reel Research from Claude Code

The user clicks **🔗 Live Link** in the app sidebar and gets a one-time `CODE`.
Paste that code here. You can then **read** what the user is looking at and **push**
commands that change it — exactly as if they clicked the buttons themselves.

- **Base URL:** `https://web-production-fa4fe.up.railway.app`
- **Auth:** the whole app is behind HTTP Basic auth, so every request needs
  `-u <YOUR_USER>:<YOUR_PASSWORD>`. (Locally, with no `DEMO_PASSWORD` set, drop the `-u` flag.)
- **Channel:** the `CODE` the user pasted. It's the capability secret — anyone with
  it can drive that browser tab, so don't log or share it.
- The browser reports its state every ~1s and applies pushed commands within ~1-2s.

## Read the current state

```bash
curl -s -u <YOUR_USER>:<YOUR_PASSWORD> \
  "https://web-production-fa4fe.up.railway.app/api/live-link?channel=CODE&state=1"
```

Returns `{"state": {...}, "latest": <highest seq applied-or-queued>}`. The `state`
blob looks like:

```json
{
  "view": "scrape",
  "profile": {"brand_name": "Fluxomate", "what_we_do": "...", "niche": "...", "relevance": "..."},
  "targets": ["hormozi"],
  "lookback": 30, "topn": 8, "force": false,
  "watch": [{"id": 1, "username": "nike", "note": "", "last_scraped_at": "..."}],
  "scrapes": [{"id": 4, "username": "hormozi", "reels_analyzed": 8, "created_at": "...",
               "lookback_days": 30, "top_n": 8, "top_hook": "...", "top_rate": 0.12}],
  "openScrape": {"id": 4, "username": "hormozi", "patterns": {"...": "..."},
                 "reels": [{"shortCode": "Cxy", "views": 120000, "likes": 9000,
                            "comments": 210, "rate": 0.078, "hook": "..."}]},
  "run": {"active": false, "finished": false, "account": "", "pct": 0, "curStage": "", "log": []},
  "chat": {"open": false, "scrape_id": null, "username": "", "thinking": false,
           "count": 2, "history": [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}]},
  "viewer": {"open": false, "title": ""}
}
```

`openScrape` is non-null only while a scrape is open in the viewer (via `openScrape`
/ `openScrapeByUsername`); it carries that scrape's full per-reel metrics + patterns.
For full detail on *any* scrape without opening it, use the read API below.

## Deep content reads (authenticated GET, beyond the relay)

The relay reports live UI state; for full stored content use the app's own read API
with the same auth:

```bash
curl -s -u <YOUR_USER>:<YOUR_PASSWORD> "https://web-production-fa4fe.up.railway.app/api/scrapes"        # all scrapes + per-reel summaries + patterns
curl -s -u <YOUR_USER>:<YOUR_PASSWORD> "https://web-production-fa4fe.up.railway.app/api/scrapes/<id>"   # one scrape, every reel's views/likes/rate/hook + patterns
curl -s -u <YOUR_USER>:<YOUR_PASSWORD> "https://web-production-fa4fe.up.railway.app/api/stats"          # totals
curl -s -u <YOUR_USER>:<YOUR_PASSWORD> "https://web-production-fa4fe.up.railway.app/api/profile"        # brand/memory
```

The deepest analysis (transcripts, why-it-performed, per-reel breakdowns) flows
through the scrape chat — push an `ask` command and read the reply back from
`state.chat.history`.

## Push a command

```bash
curl -s -u <YOUR_USER>:<YOUR_PASSWORD> -X POST \
  "https://web-production-fa4fe.up.railway.app/api/live-link" \
  -H 'content-type: application/json' \
  -d '{"channel":"CODE","push":{"action":"addTarget","username":"hormozi"}}'
```

Returns `{"ok": true, "seq": N}`. Invalid/unknown commands return HTTP **400** with
`{"error": "..."}` — that's the whitelist rejecting anything not in the vocabulary.

## Command vocabulary

Every command is `{"action": "...", ...args}`. These map 1:1 to the app's own buttons.

| action | args | what it does |
|---|---|---|
| `setView` | `view`: `home`\|`scrape`\|`watch`\|`memory` | switch the main view |
| `addTarget` | `username` | add a creator to the scrape list |
| `removeTarget` | `username` | remove a creator from the scrape list |
| `clearTargets` | — | empty the scrape list |
| `setLookback` | `days`: `30`\|`60`\|`90` | set the lookback window |
| `setTopN` | `n`: `3`–`12` | set top reels per account |
| `setForce` | `value`: `true`\|`false` | toggle "re-analyze (ignore cache)" |
| `startRun` | — | start the scrape/analyze job for current targets |
| `addWatch` | `username`, `note?` | add a creator to the watchlist |
| `removeWatch` | `id` | remove a watchlist entry by id |
| `scrapeAllWatched` | — | load all watched creators as targets and run |
| `setProfile` | `field`: `brand_name`\|`what_we_do`\|`niche`\|`relevance`, `value` | edit a Memory field (not saved until `saveProfile`) |
| `saveProfile` | — | persist the Memory fields |
| `openScrape` | `id` | open a finished scrape's dashboard |
| `openScrapeByUsername` | `username` | open the latest scrape for that handle |
| `closeViewer` | — | close the dashboard viewer + clear chat scope |
| `ask` | `text` | open the chat and ask the AI a question (reply lands in `state.chat.history`) |
| `clearChat` | — | start a fresh conversation in the open scrape's chat |
| `resetRun` | — | clear the run view to start a new scrape |

### Typical flow

```bash
URL=https://web-production-fa4fe.up.railway.app
C=CODE                                   # the code the user pasted
A="curl -s -u <YOUR_USER>:<YOUR_PASSWORD>"

# 1. see where the user is
$A "$URL/api/live-link?channel=$C&state=1"

# 2. set up and launch a scrape
$A -X POST "$URL/api/live-link" -H 'content-type: application/json' -d "{\"channel\":\"$C\",\"push\":{\"action\":\"setView\",\"view\":\"scrape\"}}"
$A -X POST "$URL/api/live-link" -H 'content-type: application/json' -d "{\"channel\":\"$C\",\"push\":{\"action\":\"addTarget\",\"username\":\"hormozi\"}}"
$A -X POST "$URL/api/live-link" -H 'content-type: application/json' -d "{\"channel\":\"$C\",\"push\":{\"action\":\"setTopN\",\"n\":6}}"
$A -X POST "$URL/api/live-link" -H 'content-type: application/json' -d "{\"channel\":\"$C\",\"push\":{\"action\":\"startRun\"}}"

# 3. poll state to watch progress (run.pct, run.curStage, run.log)
$A "$URL/api/live-link?channel=$C&state=1"
```

A tiny Python helper (`live_link.py`) is included for convenience:

```bash
python live_link.py state CODE
python live_link.py push  CODE addTarget username=hormozi
python live_link.py push  CODE setTopN n=6
```
