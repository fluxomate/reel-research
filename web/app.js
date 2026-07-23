/* Reel Research — Alpine app logic */
function app() {
  return {
    view: 'home',
    profile: { brand_name: '', what_we_do: '', niche: '', relevance: '' },
    stats: {}, scrapes: [], watch: [],
    targets: [], draft: '', wDraft: '',
    lookback: 30, topn: 8, force: false,
    toast: '',
    viewer: { open: false, src: '', title: '' },

    // Live Link — lets an external Claude Code session drive this app.
    live: { active: false, code: '', lastSeq: 0, status: '' },
    _liveStateTimer: null, _livePollTimer: null,

    chat: {
      open: false, messages: [], draft: '', thinking: false,
      scrape_id: null, username: '',
      suggestions: [
        'What hooks should I steal for my own content?',
        'What pattern do the top reels share?',
        'Give me 3 hook ideas tailored to my brand.',
      ],
    },

    stageList: [
      { key: 'scrape',    label: 'Scrape' },
      { key: 'rank',      label: 'Rank' },
      { key: 'analyze',   label: 'Analyze' },
      { key: 'patterns',  label: 'Patterns' },
      { key: 'dashboard', label: 'Dashboard' },
    ],
    curStage: '',
    run: {
      active: false, finished: false, account: '', acctIndex: 0, acctTotal: 1,
      pct: 0, cells: [], log: [], results: [], totalAnalyzed: 0,
    },

    // ---------- boot ----------
    async boot() {
      await Promise.all([this.loadProfile(), this.loadStats(), this.loadScrapes(), this.loadWatch()]);
    },
    async loadProfile() { this.profile = await (await fetch('/api/profile')).json(); },
    async loadStats()   { this.stats   = await (await fetch('/api/stats')).json(); },
    async loadScrapes() { this.scrapes = await (await fetch('/api/scrapes')).json(); },
    async loadWatch()   { this.watch   = await (await fetch('/api/watchlist')).json(); },

    // ---------- helpers ----------
    pct(x) { return x ? (x * 100).toFixed(2) + '%' : '—'; },
    fmt(n) { n = +n || 0; if (n >= 1e6) return (n/1e6).toFixed(1)+'M'; if (n >= 1e3) return (n/1e3).toFixed(1)+'K'; return ''+n; },
    ago(ts) {
      if (!ts) return '';
      const d = new Date(ts.replace(' ', 'T') + 'Z'); const s = (Date.now() - d) / 1000;
      if (s < 60) return 'just now'; if (s < 3600) return Math.floor(s/60)+'m ago';
      if (s < 86400) return Math.floor(s/3600)+'h ago'; return Math.floor(s/86400)+'d ago';
    },
    flash(m) { this.toast = m; setTimeout(() => this.toast = '', 2600); },

    // ---------- targets ----------
    addTarget() { this.addTargetName(this.draft); this.draft = ''; },
    addTargetName(name) {
      name = (name || '').replace(/^@/, '').trim().toLowerCase();
      if (name && !this.targets.includes(name)) this.targets.push(name);
    },

    // ---------- profile ----------
    async saveProfile() {
      await fetch('/api/profile', { method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify(this.profile) });
      this.flash('Memory saved ✓');
    },

    // ---------- watchlist ----------
    async addWatch() {
      const name = this.wDraft.replace(/^@/, '').trim().toLowerCase();
      if (!name) return;
      await fetch('/api/watchlist', { method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ username: name }) });
      this.wDraft = ''; await this.loadWatch(); await this.loadStats();
      this.flash('Added to watchlist ✓');
    },
    async removeWatch(id) {
      await fetch('/api/watchlist/' + id, { method: 'DELETE' });
      await this.loadWatch(); await this.loadStats();
    },
    scrapeAllWatched() {
      this.targets = this.watch.map(w => w.username);
      this.view = 'scrape'; this.startRun();
    },

    // ---------- stage display ----------
    stageIndex(k) { return this.stageList.findIndex(s => s.key === k); },
    get curStageIndex() { return this.stageIndex(this.curStage); },
    stageClass(k) {
      const ci = this.curStageIndex, si = this.stageIndex(k);
      if (this.run.finished) return 'done';
      if (k === this.curStage) return 'active';
      if (si >= 0 && ci >= 0 && si < ci) return 'done';
      return '';
    },

    // ---------- the live run ----------
    resetRun() {
      this.run = { active:false, finished:false, account:'', acctIndex:0, acctTotal:1,
        pct:0, cells:[], log:[], results:[], totalAnalyzed:0 };
      this.curStage = '';
    },
    prepCells(n) {
      this.run.cells = Array.from({ length: n }, (_, i) => ({
        index: i+1, status: 'pending', thumb: '', rate: 0, views: 0, shortCode: '' }));
    },
    pushLog(m) {
      this.run.log.push(m);
      this.$nextTick(() => { const el = this.$refs.log; if (el) el.scrollTop = el.scrollHeight; });
    },

    async startRun() {
      if (this.targets.length === 0) return;
      this.resetRun();
      this.run.active = true;
      this.run.acctTotal = this.targets.length;
      this.prepCells(this.topn);
      const body = { usernames: this.targets, lookback_days: this.lookback, top_n: this.topn, force: this.force };
      const res = await fetch('/api/jobs', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body) });
      const { job_id, error } = await res.json();
      if (error) { this.flash('Error: ' + error); this.run.active = false; return; }
      this.stream(job_id);
    },

    stream(jid) {
      const es = new EventSource('/api/jobs/' + jid + '/stream');
      es.onmessage = (ev) => {
        const e = JSON.parse(ev.data);
        this.handle(e);
        if (e.stage === '_end' || e.stage === 'job_done' || e.stage === 'job_error') es.close();
      };
      es.onerror = () => { es.close(); if (!this.run.finished) this.finishRun(); };
    },

    handle(e) {
      switch (e.stage) {
        case 'batch':
          this.run.account = e.username; this.run.acctIndex = e.account_index;
          this.run.acctTotal = e.account_total;
          this.prepCells(this.topn); this.curStage = ''; this.run.pct = 4;
          this.pushLog(`Account ${e.account_index}/${e.account_total}: @${e.username}`);
          break;
        case 'scrape':
          this.run.account = e.username || this.run.account; this.curStage = 'scrape';
          this.run.pct = 10; this.pushLog(e.message); break;
        case 'rank':
          this.curStage = 'rank'; this.run.pct = 22; this.pushLog(e.message); break;
        case 'analyze': {
          this.curStage = 'analyze';
          const c = this.run.cells[e.index - 1];
          if (c) { c.status = 'analyzing'; c.thumb = e.thumb || ''; c.rate = e.rate || 0; c.views = e.views || 0; c.shortCode = e.shortCode; }
          this.run.pct = 22 + Math.round((e.index - 1) / e.total * 55);
          this.pushLog(`Analyzing reel ${e.index}/${e.total} — ${this.pct(e.rate)} eng.`);
          break;
        }
        case 'analyze_done': {
          const c = this.run.cells[e.index - 1];
          if (c) c.status = 'filled';
          this.run.pct = 22 + Math.round(e.index / e.total * 55);
          break;
        }
        case 'patterns':
          this.curStage = 'patterns'; this.run.pct = 84; this.pushLog(e.message); break;
        case 'dashboard':
          this.curStage = 'dashboard'; this.run.pct = 94; this.pushLog(e.message); break;
        case 'account_done':
          this.run.pct = 100; this.run.totalAnalyzed += (e.analyzed || 0);
          this.pushLog(`✓ Done @${e.username} — ${e.analyzed} reels`); break;
        case 'account_error':
          this.pushLog(`⚠ @${e.username}: ${e.message}`); break;
        case 'all_done':
          this.run.results = e.results || []; break;
        case 'job_error':
          this.pushLog('⚠ ' + e.message); this.flash('Job error'); this.finishRun(); break;
        case 'job_done':
        case '_end':
          this.finishRun(); break;
      }
    },

    async finishRun() {
      if (this.run.finished) return;
      this.run.active = false; this.run.finished = true; this.curStage = '';
      this.run.pct = 100;
      await Promise.all([this.loadScrapes(), this.loadStats(), this.loadWatch()]);
      if (this.run.results.length === 0 && this.scrapes.length) {
        // fall back: pick the latest scrapes for the run's accounts
        this.run.results = this.scrapes.slice(0, this.targets.length)
          .map(s => ({ username: s.username, scrape_id: s.id, ok: true }));
      }
    },

    // ---------- viewer ----------
    openScrape(s) {
      this.viewer = { open: true, title: '@' + s.username, src: dashUrl(s) };
      // Switch chat context to this scrape so questions are scoped to it.
      this.chat.scrape_id = s.id; this.chat.username = s.username;
      this.chat.messages = []; // fresh conversation per scrape
      this.chat.suggestions = [
        `What's the single best hook from @${s.username}?`,
        `What patterns repeat across these ${s.reels_analyzed} reels?`,
        `Give me 3 hook ideas tailored to my brand inspired by these.`,
      ];
    },
    async openScrapeId(id) {
      const s = await (await fetch('/api/scrapes/' + id)).json();
      this.openScrape(s);
    },

    // ---------- live link ----------
    genLiveCode() {
      // Cryptographically random, URL-safe, ~32 chars (24 bytes base64url).
      const b = new Uint8Array(24);
      crypto.getRandomValues(b);
      return btoa(String.fromCharCode(...b)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    },
    liveSnapshot() {
      // The "current state" Claude reads — reuses the app's own reactive state.
      // The scrape currently open in the viewer/chat is sent in FULL (per-reel
      // metrics + patterns) so Claude can see content, not just counts.
      const openId = this.chat.scrape_id;
      const open = openId ? this.scrapes.find(s => s.id === openId) : null;
      return {
        view: this.view,
        profile: { ...this.profile },
        targets: [...this.targets],
        lookback: this.lookback, topn: this.topn, force: this.force,
        watch: this.watch.map(w => ({ id: w.id, username: w.username, note: w.note, last_scraped_at: w.last_scraped_at })),
        scrapes: this.scrapes.map(s => ({
          id: s.id, username: s.username, reels_analyzed: s.reels_analyzed, created_at: s.created_at,
          lookback_days: s.lookback_days, top_n: s.top_n,
          top_hook: (s.top_summary && s.top_summary[0] ? s.top_summary[0].hook : '') || '',
          top_rate: (s.top_summary && s.top_summary[0] ? s.top_summary[0].rate : 0) || 0,
        })),
        openScrape: open ? {
          id: open.id, username: open.username, reels_analyzed: open.reels_analyzed,
          lookback_days: open.lookback_days, top_n: open.top_n,
          patterns: open.patterns || null,
          reels: (open.top_summary || []).map(r => ({
            shortCode: r.shortCode, url: r.url, views: r.views, likes: r.likes,
            comments: r.comments, rate: r.rate, hook: r.hook,
          })),
        } : null,
        run: {
          active: this.run.active, finished: this.run.finished, account: this.run.account,
          acctIndex: this.run.acctIndex, acctTotal: this.run.acctTotal, pct: this.run.pct,
          curStage: this.curStage, totalAnalyzed: this.run.totalAnalyzed, log: this.run.log.slice(-20),
        },
        chat: {
          open: this.chat.open, scrape_id: this.chat.scrape_id, username: this.chat.username,
          thinking: this.chat.thinking, count: this.chat.messages.length,
          history: this.chat.messages.slice(-30),   // full recent turns, not just the last reply
        },
        viewer: { open: this.viewer.open, title: this.viewer.title },
        ts: Date.now(),
      };
    },
    startLiveLink() {
      this.live.code = this.genLiveCode();
      this.live.lastSeq = 0;
      this.live.active = true;
      this.live.status = 'live';
      this.copyLiveInstructions();          // auto-copy the paste-block (within the click gesture)
      this.pushLiveState();                 // report immediately
      this._liveStateTimer = setInterval(() => this.pushLiveState(), 1000);
      this._livePollTimer = setInterval(() => this.pollLiveCommands(), 1000);
    },
    stopLiveLink() {
      this.live.active = false; this.live.status = '';
      clearInterval(this._liveStateTimer); this._liveStateTimer = null;
      clearInterval(this._livePollTimer); this._livePollTimer = null;
    },
    liveInstructions() {
      // A self-contained, paste-into-Claude-Code block with the code filled in.
      const origin = window.location.origin;
      const local = /^(localhost|127\.|0\.0\.0\.0|\[?::1)/.test(window.location.hostname);
      // App is behind HTTP Basic auth in deployment; locally there's no password.
      const auth = local ? '' : ' -u <YOUR_USER>:<YOUR_PASSWORD>';
      const authNote = local ? '' : '\n- Auth: every request needs `-u <YOUR_USER>:<YOUR_PASSWORD>` (app is behind HTTP Basic auth — swap in your DEMO_USER/DEMO_PASSWORD).';
      const c = this.live.code;
      return `# Drive my Reel Research app via Live Link

I opened a Live Link in my Reel Research app. Use the relay below to read the live
state and push commands — you act exactly as if I clicked the buttons myself.

- Base URL: ${origin}
- Channel code: ${c}${authNote}
- The browser reports its state every ~1s and applies pushed commands within ~1-2s.
- The channel code is a capability secret — don't share or log it.

## Read the current state
\`\`\`bash
curl -s${auth} "${origin}/api/live-link?channel=${c}&state=1"
\`\`\`

## Push a command
\`\`\`bash
curl -s${auth} -X POST "${origin}/api/live-link" \\
  -H 'content-type: application/json' \\
  -d '{"channel":"${c}","push":{"action":"addTarget","username":"hormozi"}}'
\`\`\`
Valid push → {"ok":true,"seq":N}. Unknown/invalid command → HTTP 400.

The live state includes: profile, targets, settings, watchlist, scrape list (with
top hook/rate), run progress, full recent chat history, and — when a scrape is
open — its full per-reel metrics + patterns under \`openScrape\`.

## Deep content reads (authenticated GET, beyond the relay)
The app's own read API is available with the same auth — use it for full detail:
\`\`\`bash
curl -s${auth} "${origin}/api/scrapes"          # all scrapes, per-reel summaries + patterns
curl -s${auth} "${origin}/api/scrapes/<id>"     # one scrape: every reel's views/likes/rate/hook + patterns
curl -s${auth} "${origin}/api/stats"            # totals
curl -s${auth} "${origin}/api/profile"          # brand/memory
\`\`\`

## Command vocabulary (action + args)
- setView { view: home | scrape | watch | memory }
- addTarget { username }
- removeTarget { username }
- clearTargets { }
- setLookback { days: 30 | 60 | 90 }
- setTopN { n: 3..12 }
- setForce { value: true | false }
- startRun { }
- addWatch { username, note? }
- removeWatch { id }
- scrapeAllWatched { }
- setProfile { field: brand_name | what_we_do | niche | relevance, value }
- saveProfile { }
- openScrape { id }
- openScrapeByUsername { username }   # opens the latest scrape for that handle
- closeViewer { }
- ask { text }                         # asks the open scrape's chat; reply appears in state.chat.history
- clearChat { }
- resetRun { }
`;
    },
    copyLiveInstructions() {
      const text = this.liveInstructions();
      const ok = () => this.flash('Live Link + instructions copied — paste into Claude Code ✓');
      const fail = () => { this.flash('Copy blocked — code shown, copy it manually'); };
      if (navigator.clipboard?.writeText) navigator.clipboard.writeText(text).then(ok, fail);
      else fail();
    },
    async pushLiveState() {
      if (!this.live.active) return;
      try {
        await fetch('/api/live-link', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ channel: this.live.code, state: this.liveSnapshot() }) });
      } catch (e) { /* transient network errors are fine; next tick retries */ }
    },
    async pollLiveCommands() {
      if (!this.live.active) return;
      try {
        const r = await fetch(`/api/live-link?channel=${encodeURIComponent(this.live.code)}&after=${this.live.lastSeq}`);
        const data = await r.json();
        // Clamp cursor if the server restarted (latest < our lastSeq).
        if (typeof data.latest === 'number' && this.live.lastSeq > data.latest) this.live.lastSeq = data.latest;
        for (const item of (data.commands || [])) {
          try { await this.applyLiveCommand(item.cmd); } catch (e) { this.pushLog('⚠ live cmd failed: ' + e.message); }
          this.live.lastSeq = item.seq;
        }
      } catch (e) { /* ignore, retry next tick */ }
    },
    async applyLiveCommand(cmd) {
      // Dispatch to the SAME functions the UI buttons call — no new mutation paths.
      switch (cmd.action) {
        case 'setView': this.view = cmd.view; break;
        case 'addTarget': this.addTargetName(cmd.username); break;
        case 'removeTarget': {
          const n = (cmd.username || '').replace(/^@/, '').trim().toLowerCase();
          const i = this.targets.indexOf(n); if (i >= 0) this.targets.splice(i, 1); break;
        }
        case 'clearTargets': this.targets = []; break;
        case 'setLookback': this.lookback = cmd.days; break;
        case 'setTopN': this.topn = cmd.n; break;
        case 'setForce': this.force = cmd.value; break;
        case 'startRun': this.view = 'scrape'; await this.startRun(); break;
        case 'addWatch': this.wDraft = cmd.username; await this.addWatch(); break;
        case 'removeWatch': await this.removeWatch(cmd.id); break;
        case 'scrapeAllWatched': this.scrapeAllWatched(); break;
        case 'setProfile': this.profile[cmd.field] = cmd.value; break;
        case 'saveProfile': await this.saveProfile(); break;
        case 'openScrape': await this.openScrapeId(cmd.id); break;
        case 'openScrapeByUsername': {
          const n = (cmd.username || '').replace(/^@/, '').trim().toLowerCase();
          const s = this.scrapes.find(x => x.username === n);   // scrapes are newest-first
          if (s) this.openScrape(s); else this.flash('No scrape for @' + n);
          break;
        }
        case 'closeViewer':
          this.viewer.open = false; this.chat.scrape_id = null; this.chat.username = ''; this.chat.messages = []; break;
        case 'ask': this.chat.open = true; await this.sendChat(cmd.text); break;
        case 'clearChat': this.chat.messages = []; break;
        case 'resetRun': this.resetRun(); break;
        default: return;
      }
      this.flash('Live · ' + cmd.action);
      this.pushLiveState();                 // report the new state right away
    },

    // ---------- chat ----------
    md(text) {
      // Minimal markdown -> HTML so Gemini's lists/bold render cleanly.
      const esc = (s)=>s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
      let out = esc(text || '')
        .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
        .replace(/`([^`]+)`/g, '<code>$1</code>')
        .replace(/^### (.*)$/gm, '<b>$1</b>')
        .replace(/^## (.*)$/gm, '<b>$1</b>')
        .replace(/^- (.*)$/gm, '• $1');
      return out;
    },
    autoGrow(el) { el.style.height='auto'; el.style.height = Math.min(140, el.scrollHeight)+'px'; },
    scrollChat() {
      this.$nextTick(()=>{ const el = this.$refs.chatScroll; if (el) el.scrollTop = el.scrollHeight; });
    },
    async sendChat(forcedText) {
      const text = (forcedText || this.chat.draft).trim();
      if (!text || this.chat.thinking) return;
      this.chat.messages.push({ role: 'user', content: text });
      this.chat.draft = '';
      this.chat.thinking = true;
      this.scrollChat();
      try {
        const r = await fetch('/api/chat', {
          method: 'POST', headers: {'Content-Type':'application/json'},
          body: JSON.stringify({ messages: this.chat.messages, scrape_id: this.chat.scrape_id })
        });
        const data = await r.json();
        this.chat.messages.push({ role: 'assistant', content: data.content || data.error || '(no reply)' });
      } catch (e) {
        this.chat.messages.push({ role: 'assistant', content: '⚠ ' + e.message });
      } finally {
        this.chat.thinking = false;
        this.scrollChat();
      }
    },
  };
}

function dashUrl(s) {
  // dashboard_path is an absolute path; serve it via /output/<username>/dashboard.html
  return `/output/${slug(s.username)}/dashboard.html?t=${Date.now()}`;
}
function slug(t) { return (t || '').replace(/[^a-zA-Z0-9_-]+/g, '_').replace(/^_+|_+$/g, '').toLowerCase(); }
