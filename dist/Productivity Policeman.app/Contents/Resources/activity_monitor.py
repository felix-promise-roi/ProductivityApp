"""
Mac Activity Monitor — Proof of Concept
Polls the active window every 3 seconds using AppleScript, logs to CSV,
and serves a live dashboard at http://localhost:8080.

Run: python3 activity_monitor.py
Stop: Ctrl+C  (session log is saved automatically)

Dependencies: none (uses macOS built-in AppleScript)
Optional: flask (pip3 install flask) for a better dashboard server
"""

import os
import csv
import json
import time
import threading
import sys
import subprocess
from datetime import datetime
from collections import defaultdict
from pathlib import Path
from typing import Optional, Tuple

# ── Dashboard server (Flask preferred, http.server as fallback) ───────────────
try:
    from flask import Flask, jsonify, render_template_string
    FLASK_AVAILABLE = True
except ImportError:
    FLASK_AVAILABLE = False
    from http.server import HTTPServer, BaseHTTPRequestHandler

# ── Configuration ─────────────────────────────────────────────────────────────
POLL_INTERVAL    = 3     # seconds between window polls
SUMMARY_INTERVAL = 60    # seconds between terminal summaries
DASHBOARD_PORT   = 8080

LOG_DIR     = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
SESSION_LOG = LOG_DIR / f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
CSV_HEADERS = ["timestamp", "app_name", "window_title", "tab_title", "tab_url", "duration_seconds"]

# Apps for which we attempt AppleScript tab/URL extraction
BROWSER_APPS = {"Safari", "Google Chrome", "Brave Browser", "Microsoft Edge", "Firefox"}

# ── Shared state (monitor thread → dashboard thread) ─────────────────────────
_lock = threading.Lock()

_state: dict = {
    "events":        [],
    "app_time":      defaultdict(float),
    "tab_time":      defaultdict(float),
    "app_switches":  0,
    "session_start": datetime.now().isoformat(),
    "paused":        False,
}


# ── AppleScript helpers ───────────────────────────────────────────────────────

def _run_applescript(script: str) -> Optional[str]:
    """Run an AppleScript snippet and return stdout, or None on error."""
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if result.returncode == 0:
            return result.stdout.strip() or None
        return None
    except Exception:
        return None


def get_active_window() -> Tuple[str, str]:
    """Return (app_name, window_title) for the current frontmost app."""
    script = """
tell application "System Events"
    set frontApp to first application process whose frontmost is true
    set appName to name of frontApp
    set winTitle to ""
    try
        set winTitle to name of front window of frontApp
    end try
    return appName & "|||" & winTitle
end tell
"""
    result = _run_applescript(script)
    if result and "|||" in result:
        parts = result.split("|||", 1)
        return parts[0].strip(), parts[1].strip()
    return "Unknown", ""


def get_browser_tab(app_name: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Return (tab_title, tab_url) for supported browsers using AppleScript.
    Returns (None, None) if the app is not a tracked browser or query fails.
    """
    if app_name not in BROWSER_APPS:
        return None, None

    if app_name == "Safari":
        script = """
tell application "Safari"
    set t to name of current tab of front window
    set u to URL of current tab of front window
    return t & "|||" & u
end tell
"""
    elif app_name in ("Google Chrome", "Brave Browser", "Microsoft Edge"):
        script = f"""
tell application "{app_name}"
    set t to title of active tab of front window
    set u to URL of active tab of front window
    return t & "|||" & u
end tell
"""
    else:
        return None, None

    result = _run_applescript(script)
    if result and "|||" in result:
        parts = result.split("|||", 1)
        return parts[0].strip() or None, parts[1].strip() or None
    return None, None


# ── CSV logging ───────────────────────────────────────────────────────────────

def _append_csv(row: dict) -> None:
    is_new = not SESSION_LOG.exists()
    with open(SESSION_LOG, "a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_HEADERS)
        if is_new:
            writer.writeheader()
        writer.writerow(row)


# ── Monitor loop ──────────────────────────────────────────────────────────────

def _commit_window(
    app: str,
    title: str,
    tab_title: Optional[str],
    tab_url: Optional[str],
    duration: float,
) -> None:
    """Persist one completed window session to CSV and shared state."""
    row = {
        "timestamp":        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "app_name":         app,
        "window_title":     title,
        "tab_title":        tab_title or "",
        "tab_url":          tab_url or "",
        "duration_seconds": round(duration, 2),
    }
    _append_csv(row)
    with _lock:
        _state["events"].append(row)
        _state["app_time"][app] += duration
        if tab_title:
            _state["tab_time"][(app, tab_title)] += duration
        _state["app_switches"] += 1


def _print_summary() -> None:
    with _lock:
        app_time = dict(_state["app_time"])
        switches = _state["app_switches"]
        events   = list(_state["events"])

    top_apps    = sorted(app_time.items(), key=lambda x: x[1], reverse=True)[:3]
    recent_tabs = [e for e in events if e["tab_title"]][-5:]

    print("\n── 60-second Summary " + "─" * 40)
    print(f"  App switches : {switches}")
    print("  Top 3 apps   :")
    for name, secs in top_apps:
        print(f"    {name:<30} {secs:>6.0f}s")
    if recent_tabs:
        print("  Recent browser tabs:")
        for e in recent_tabs:
            print(f"    [{e['app_name']}]  {e['tab_title']}  ({e['duration_seconds']}s)")
    print("─" * 61 + "\n")


def monitor_loop() -> None:
    """Blocking polling loop. Call from the main thread."""
    current_app:       Optional[str] = None
    current_title:     Optional[str] = None
    current_tab_title: Optional[str] = None
    current_tab_url:   Optional[str] = None
    window_start = time.monotonic()
    last_summary = time.monotonic()

    print(f"\nMonitoring started  •  log → {SESSION_LOG}")
    print(f"Dashboard           •  http://localhost:{DASHBOARD_PORT}")
    print("Press Ctrl+C to stop.\n")

    while True:
        with _lock:
            paused = _state["paused"]
        if paused:
            time.sleep(POLL_INTERVAL)
            continue

        app_name, window_title = get_active_window()
        tab_title, tab_url = get_browser_tab(app_name)
        now = time.monotonic()

        switched = (app_name != current_app) or (window_title != current_title)

        if switched:
            if current_app is not None:
                _commit_window(
                    current_app,
                    current_title,
                    current_tab_title,
                    current_tab_url,
                    now - window_start,
                )
            current_app       = app_name
            current_title     = window_title
            current_tab_title = tab_title
            current_tab_url   = tab_url
            window_start      = now
        else:
            # Update tab info even without an app switch (tab may have changed)
            current_tab_title = tab_title
            current_tab_url   = tab_url

        if now - last_summary >= SUMMARY_INTERVAL:
            _print_summary()
            last_summary = now

        time.sleep(POLL_INTERVAL)


# ── Dashboard HTML ────────────────────────────────────────────────────────────

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>Activity Monitor</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=DM+Mono:wght@400;500&display=swap');
  * { box-sizing: border-box; margin: 0; padding: 0; }
  :root {
    --bg: #13141f; --surface: #1c1e2e; --surface2: #242638;
    --border: #2e3048; --text: #e4e6f0; --muted: #6b7094;
    --accent: #7c7ff5;
    --c0:#7c7ff5; --c1:#f472b6; --c2:#fb923c; --c3:#34d399;
    --c4:#60a5fa; --c5:#f87171; --c6:#a78bfa; --c7:#fbbf24;
  }
  body { font-family: 'DM Sans', sans-serif; background: var(--bg);
         color: var(--text); min-height: 100vh; padding: 0; }

  /* ── Header ── */
  header { display:flex; align-items:center; justify-content:space-between;
            padding: 18px 28px; border-bottom: 1px solid var(--border);
            background: var(--surface); }
  .logo { display:flex; align-items:center; gap:10px; }
  .logo-icon { width:28px; height:28px; background: linear-gradient(135deg,#7c7ff5,#f472b6);
               border-radius:8px; display:flex; align-items:center; justify-content:center;
               font-size:14px; }
  .logo-text { font-size:1.1rem; font-weight:700; color:var(--text); }
  .live-badge { display:flex; align-items:center; gap:8px; font-size:0.8rem; color:var(--muted); }
  .live-dot { width:7px; height:7px; background:#34d399; border-radius:50%;
              animation: pulse 2s infinite; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.4} }
  .header-btns { display:flex; align-items:center; gap:8px; }
  .btn { border:none; border-radius:8px; padding:7px 14px; font-size:0.82rem;
         font-weight:600; cursor:pointer; font-family:inherit; transition:opacity .15s; }
  .btn:hover { opacity:.85; }
  .refresh-btn { background:var(--accent); color:#fff; }
  .stop-btn { background:#f59e0b22; color:#f59e0b; border:1px solid #f59e0b55; }
  .stop-btn.stopped { background:#34d39922; color:#34d399; border:1px solid #34d39955; }
  .exit-btn { background:#f8717122; color:#f87171; border:1px solid #f8717155; }

  /* ── Stat cards ── */
  .cards { display:grid; grid-template-columns:repeat(6,1fr); gap:12px;
           padding:20px 28px 0; }
  .card { background:var(--surface); border:1px solid var(--border);
          border-radius:12px; padding:16px 18px; }
  .card-label { font-size:0.7rem; font-weight:600; color:var(--muted);
                text-transform:uppercase; letter-spacing:.08em; margin-bottom:8px; }
  .card-value { font-size:1.6rem; font-weight:700; color:var(--text); line-height:1; }
  .card-value.accent { color:var(--c0); }
  .card-value.pink   { color:var(--c1); }

  /* ── Main grid ── */
  .main { display:grid; grid-template-columns:1fr 1fr; gap:16px;
          padding:16px 28px; }
  .panel { background:var(--surface); border:1px solid var(--border);
           border-radius:14px; padding:22px; }
  .panel-title { font-size:0.72rem; font-weight:700; color:var(--muted);
                 text-transform:uppercase; letter-spacing:.1em; margin-bottom:18px; }

  /* ── Donut chart ── */
  .donut-wrap { display:flex; flex-direction:column; align-items:center; }
  .donut-svg { width:220px; height:220px; }
  .donut-center { font-size:0.72rem; fill:var(--muted); }
  .donut-center-val { font-size:1.3rem; font-weight:700; fill:var(--text);
                      font-family:'DM Sans',sans-serif; }
  .legend { display:flex; flex-wrap:wrap; gap:8px 16px; margin-top:18px;
            justify-content:center; }
  .legend-item { display:flex; align-items:center; gap:5px; font-size:0.78rem;
                 color:var(--muted); }
  .legend-dot { width:8px; height:8px; border-radius:2px; flex-shrink:0; }

  /* ── Horizontal bar chart ── */
  .hbar-row { display:flex; align-items:center; gap:10px; margin-bottom:11px; }
  .hbar-label { width:130px; font-size:0.82rem; color:var(--text); white-space:nowrap;
                overflow:hidden; text-overflow:ellipsis; flex-shrink:0; }
  .hbar-track { flex:1; background:var(--surface2); border-radius:4px; height:10px;
                overflow:hidden; }
  .hbar-fill { height:10px; border-radius:4px; transition:width .4s ease; }
  .hbar-time { font-size:0.78rem; color:var(--muted); width:48px; text-align:right;
               font-family:'DM Mono',monospace; flex-shrink:0; }

  /* ── Timeline ── */
  .timeline-wrap { padding-top:4px; }
  .tl-grid { position:relative; height:120px; display:flex; align-items:flex-end;
             gap:3px; }
  .tl-bar-wrap { flex:1; display:flex; flex-direction:column; align-items:center;
                 height:100%; justify-content:flex-end; }
  .tl-bar { width:100%; border-radius:4px 4px 0 0; background:var(--c0);
            transition:height .4s ease; min-height:2px; }
  .tl-labels { display:flex; gap:3px; margin-top:6px; }
  .tl-label { flex:1; text-align:center; font-size:0.65rem; color:var(--muted);
              font-family:'DM Mono',monospace; }
  .tl-yaxis { position:absolute; left:0; top:0; height:100%;
              display:flex; flex-direction:column; justify-content:space-between;
              pointer-events:none; }
  .tl-ytick { font-size:0.62rem; color:var(--muted); font-family:'DM Mono',monospace;
              white-space:nowrap; }

  /* ── Tab breakdown ── */
  .full-row { grid-column: 1 / -1; }
  .tab-row { display:flex; align-items:center; gap:12px; padding:10px 0;
             border-bottom:1px solid var(--border); }
  .tab-row:last-child { border-bottom:none; }
  .tab-badge { font-size:0.68rem; font-weight:700; padding:2px 8px; border-radius:5px;
               white-space:nowrap; flex-shrink:0; }
  .tab-info { flex:1; min-width:0; }
  .tab-title-text { font-size:0.84rem; color:var(--text); white-space:nowrap;
                    overflow:hidden; text-overflow:ellipsis; }
  .tab-url-text { font-size:0.7rem; color:var(--muted); white-space:nowrap;
                  overflow:hidden; text-overflow:ellipsis; margin-top:2px; }
  .tab-dur { font-size:0.8rem; color:var(--muted); font-family:'DM Mono',monospace;
             white-space:nowrap; flex-shrink:0; }
  .empty { color:var(--muted); font-size:0.84rem; padding:12px 0; }

  /* ── Bottom 2-col grid ── */
  .bottom-grid { display:grid; grid-template-columns:1fr 1.6fr; gap:16px;
                 padding:0 28px 28px; }
  /* Sessions table */
  .sessions-scroll { max-height:360px; overflow-y:auto; }
  .sessions-scroll::-webkit-scrollbar { width:4px; }
  .sessions-scroll::-webkit-scrollbar-thumb { background:var(--border); border-radius:2px; }
  .sess-table { width:100%; border-collapse:collapse; font-size:0.8rem; }
  .sess-table th { font-size:0.65rem; font-weight:700; color:var(--muted);
                   text-transform:uppercase; letter-spacing:.08em;
                   padding:0 8px 10px; text-align:left; white-space:nowrap; }
  .sess-table th:last-child { text-align:right; }
  .sess-table td { padding:7px 8px; border-top:1px solid var(--border); vertical-align:middle; }
  .sess-table td:last-child { text-align:right; color:var(--muted);
                               font-family:'DM Mono',monospace; white-space:nowrap; }
  .sess-time { color:var(--muted); font-family:'DM Mono',monospace; white-space:nowrap; font-size:0.75rem; }
  .sess-title { color:var(--text); white-space:nowrap; overflow:hidden;
                text-overflow:ellipsis; max-width:220px; display:block; }
  .sess-badge { font-size:0.65rem; font-weight:700; padding:2px 7px; border-radius:5px; white-space:nowrap; }
  /* Browser URLs table */
  .url-table { width:100%; border-collapse:collapse; font-size:0.8rem; }
  .url-table th { font-size:0.65rem; font-weight:700; color:var(--muted);
                  text-transform:uppercase; letter-spacing:.08em;
                  padding:0 8px 10px; text-align:left; }
  .url-table th:nth-child(3), .url-table th:nth-child(4) { text-align:right; }
  .url-table td { padding:8px 8px; border-top:1px solid var(--border); vertical-align:middle; }
  .url-table td:nth-child(3), .url-table td:nth-child(4) { text-align:right;
    color:var(--muted); font-family:'DM Mono',monospace; white-space:nowrap; }
  .url-name { color:var(--text); font-size:0.82rem; }
  .url-domain { color:var(--c0); font-size:0.75rem; }
  .url-path { color:var(--muted); font-size:0.7rem; }
</style>
</head>
<body>

<header>
  <div class="logo">
    <div class="logo-icon">📊</div>
    <div class="logo-text">Activity Monitor</div>
  </div>
  <div class="live-badge">
    <div class="live-dot"></div>
    <span>Live · updated <span id="updated-time">—</span></span>
  </div>
  <div class="header-btns">
    <button class="btn refresh-btn" onclick="refresh()">↻ Refresh</button>
    <button class="btn stop-btn" id="stop-btn" onclick="toggleStop()">⏹ Stop Session</button>
    <button class="btn exit-btn" onclick="exitApp()">✕ Exit</button>
  </div>
</header>

<div class="cards">
  <div class="card"><div class="card-label">Total Tracked</div>
    <div class="card-value accent" id="total-time">—</div></div>
  <div class="card"><div class="card-label">Sessions Logged</div>
    <div class="card-value" id="sessions-logged">—</div></div>
  <div class="card"><div class="card-label">App Switches</div>
    <div class="card-value" id="app-switches">—</div></div>
  <div class="card"><div class="card-label">Apps Tracked</div>
    <div class="card-value" id="apps-count">—</div></div>
  <div class="card"><div class="card-label">Top App</div>
    <div class="card-value pink" id="top-app" style="font-size:1rem;padding-top:4px">—</div></div>
  <div class="card"><div class="card-label">URLs Visited</div>
    <div class="card-value" id="urls-count">—</div></div>
</div>

<div class="main">
  <!-- Donut -->
  <div class="panel">
    <div class="panel-title">Time Per App</div>
    <div class="donut-wrap">
      <svg class="donut-svg" viewBox="0 0 200 200" id="donut-svg">
        <text x="100" y="95" text-anchor="middle" class="donut-center-val" id="donut-val">—</text>
        <text x="100" y="112" text-anchor="middle" class="donut-center">total tracked</text>
      </svg>
      <div class="legend" id="donut-legend"></div>
    </div>
  </div>

  <!-- Horizontal bars -->
  <div class="panel">
    <div class="panel-title">Top Apps by Duration</div>
    <div id="hbar-container"><div class="empty">No data yet…</div></div>
  </div>

  <!-- Timeline -->
  <div class="panel full-row">
    <div class="panel-title">Activity Timeline (10-min buckets)</div>
    <div class="timeline-wrap">
      <div style="position:relative; padding-left:44px;">
        <div class="tl-yaxis" id="tl-yaxis"></div>
        <div class="tl-grid" id="tl-grid"></div>
        <div class="tl-labels" id="tl-labels"></div>
      </div>
    </div>
  </div>

  <!-- Tab breakdown -->
  <div class="panel full-row">
    <div class="panel-title">Browser Tab Breakdown</div>
    <div id="tab-list"><div class="empty">No browser activity yet…</div></div>
  </div>
</div>

<!-- Bottom: Browser URLs + Sessions side by side -->
<div class="bottom-grid">
  <!-- Browser URLs -->
  <div class="panel">
    <div class="panel-title">Browser URLs (<span id="url-count">0</span>)</div>
    <table class="url-table" id="url-table">
      <thead><tr>
        <th>Tab Name</th><th>URL</th><th>Visits</th><th>Time</th>
      </tr></thead>
      <tbody id="url-tbody"><tr><td colspan="4"><div class="empty">No URLs yet…</div></td></tr></tbody>
    </table>
  </div>
  <!-- Sessions log -->
  <div class="panel">
    <div class="panel-title">Sessions</div>
    <div class="sessions-scroll">
      <table class="sess-table" id="sess-table">
        <thead><tr>
          <th>Time</th><th>App</th><th>Window Title</th><th>Duration</th>
        </tr></thead>
        <tbody id="sess-tbody"><tr><td colspan="4"><div class="empty">No sessions yet…</div></td></tr></tbody>
      </table>
    </div>
  </div>
</div>

<script>
const COLORS = ['#7c7ff5','#f472b6','#fb923c','#34d399','#60a5fa','#f87171','#a78bfa','#fbbf24'];

function fmt(secs) {
  if (secs < 60)   return Math.round(secs) + 's';
  if (secs < 3600) return (secs/60).toFixed(0) + 'm ' + (secs%60).toFixed(0) + 's';
  return (secs/3600).toFixed(1) + 'h';
}
function fmtShort(secs) {
  if (secs < 60)   return Math.round(secs) + 's';
  if (secs < 3600) return Math.round(secs/60) + 'm';
  return (secs/3600).toFixed(1) + 'h';
}

function drawDonut(apps, totalSecs) {
  const svg = document.getElementById('donut-svg');
  // Remove old paths
  svg.querySelectorAll('path').forEach(p => p.remove());
  document.getElementById('donut-val').textContent = fmt(totalSecs);

  if (!apps.length) return;
  const cx=100, cy=100, r=72, inner=46;
  let angle = -Math.PI/2;
  apps.forEach(([name, secs], i) => {
    const slice = (secs/totalSecs) * Math.PI * 2;
    const x1=cx+r*Math.cos(angle), y1=cy+r*Math.sin(angle);
    const x2=cx+r*Math.cos(angle+slice), y2=cy+r*Math.sin(angle+slice);
    const xi1=cx+inner*Math.cos(angle), yi1=cy+inner*Math.sin(angle);
    const xi2=cx+inner*Math.cos(angle+slice), yi2=cy+inner*Math.sin(angle+slice);
    const large = slice > Math.PI ? 1 : 0;
    const path = document.createElementNS('http://www.w3.org/2000/svg','path');
    path.setAttribute('d',
      `M ${x1} ${y1} A ${r} ${r} 0 ${large} 1 ${x2} ${y2}
       L ${xi2} ${yi2} A ${inner} ${inner} 0 ${large} 0 ${xi1} ${yi1} Z`);
    path.setAttribute('fill', COLORS[i % COLORS.length]);
    path.style.cursor='default';
    svg.insertBefore(path, svg.querySelector('text'));
    angle += slice;
  });

  // Legend
  document.getElementById('donut-legend').innerHTML = apps.slice(0,8).map(([name],i) =>
    `<div class="legend-item">
       <div class="legend-dot" style="background:${COLORS[i%COLORS.length]}"></div>
       ${name}
     </div>`).join('');
}

function drawHBars(apps) {
  const max = apps.length ? apps[0][1] : 1;
  document.getElementById('hbar-container').innerHTML = apps.length === 0
    ? '<div class="empty">No data yet…</div>'
    : apps.map(([name, secs], i) => `
      <div class="hbar-row">
        <div class="hbar-label" title="${name}">${name}</div>
        <div class="hbar-track">
          <div class="hbar-fill" style="width:${(secs/max*100).toFixed(1)}%;background:${COLORS[i%COLORS.length]}"></div>
        </div>
        <div class="hbar-time">${fmtShort(secs)}</div>
      </div>`).join('');
}

function drawTimeline(events) {
  const grid = document.getElementById('tl-grid');
  const labelsEl = document.getElementById('tl-labels');
  const yaxisEl = document.getElementById('tl-yaxis');
  if (!events.length) { grid.innerHTML='<div class="empty">No data yet…</div>'; return; }

  // Build 10-min buckets
  const buckets = {};
  events.forEach(e => {
    const d = new Date(e.timestamp);
    const slot = Math.floor((d.getHours()*60+d.getMinutes())/10);
    buckets[slot] = (buckets[slot]||0) + e.duration_seconds;
  });
  const slots = Object.keys(buckets).map(Number).sort((a,b)=>a-b);
  const maxVal = Math.max(...Object.values(buckets));

  grid.innerHTML = slots.map(s => {
    const h = (buckets[s]/maxVal*100).toFixed(1);
    return `<div class="tl-bar-wrap">
      <div class="tl-bar" style="height:${h}%"></div>
    </div>`;
  }).join('');

  labelsEl.innerHTML = slots.map(s => {
    const hh=Math.floor(s*10/60), mm=(s*10)%60;
    const ampm=hh>=12?'PM':'AM', h12=hh%12||12;
    return `<div class="tl-label">${h12}:${String(mm).padStart(2,'0')} ${ampm}</div>`;
  }).join('');

  yaxisEl.innerHTML = [maxVal, maxVal/2, 0].map(v =>
    `<div class="tl-ytick">${fmtShort(v)}</div>`).join('');
}

function drawTabs(tabs) {
  document.getElementById('tab-list').innerHTML = tabs.length === 0
    ? '<div class="empty">No browser activity yet…</div>'
    : tabs.map((t,i) => {
        const color = COLORS[i%COLORS.length];
        const bg = color + '22';
        return `<div class="tab-row">
          <span class="tab-badge" style="color:${color};background:${bg}">${t.app}</span>
          <div class="tab-info">
            <div class="tab-title-text">${t.title}</div>
            ${t.url ? `<div class="tab-url-text">${t.url}</div>` : ''}
          </div>
          <div class="tab-dur">${fmt(t.duration)}</div>
        </div>`;
      }).join('');
}

function drawSessions(events) {
  // Show most recent first
  const rows = [...events].reverse().slice(0, 100);
  document.getElementById('sess-tbody').innerHTML = rows.length === 0
    ? '<tr><td colspan="4"><div class="empty">No sessions yet…</div></td></tr>'
    : rows.map(e => {
        const appColor = appColorMap[e.app_name] || COLORS[0];
        const bg = appColor + '22';
        const t = new Date(e.timestamp);
        const timeStr = t.toLocaleTimeString('en-US',{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
        const title = e.window_title || e.tab_title || '—';
        return `<tr>
          <td class="sess-time">${timeStr}</td>
          <td><span class="sess-badge" style="color:${appColor};background:${bg}">${e.app_name}</span></td>
          <td><span class="sess-title" title="${title}">${title}</span></td>
          <td>${fmt(e.duration_seconds)}</td>
        </tr>`;
      }).join('');
}

function drawURLTable(tabSessions) {
  // Group by (app, title, url) → visits + total time
  const urlMap = {};
  tabSessions.forEach(t => {
    const key = t.url || t.title;
    if (!urlMap[key]) urlMap[key] = {title:t.title, url:t.url, app:t.app, visits:0, time:0};
    urlMap[key].visits++;
    urlMap[key].time += t.duration;
  });
  const rows = Object.values(urlMap).sort((a,b)=>b.time-a.time);
  document.getElementById('url-count').textContent = rows.length;
  document.getElementById('url-tbody').innerHTML = rows.length === 0
    ? '<tr><td colspan="4"><div class="empty">No URLs yet…</div></td></tr>'
    : rows.map(r => {
        let domain = '', path = '';
        try { const u=new URL(r.url||'http://'+r.title); domain=u.hostname; path=u.pathname===('/')?'':u.pathname; } catch(e){}
        return `<tr>
          <td><div class="url-name">${r.title||'—'}</div></td>
          <td><span class="url-domain">${domain||r.url||'—'}</span><span class="url-path">${path}</span></td>
          <td>${r.visits}</td>
          <td>${fmt(r.time)}</td>
        </tr>`;
      }).join('');
}

// Build app→color map from top_apps order so badges match chart colors
let appColorMap = {};
let sessionStopped = false;
let autoRefreshInterval = null;

async function toggleStop() {
  const btn = document.getElementById('stop-btn');
  const dot = document.querySelector('.live-dot');
  if (!sessionStopped) {
    await fetch('/api/stop', {method:'POST'});
    sessionStopped = true;
    btn.textContent = '▶ Resume Session';
    btn.classList.add('stopped');
    dot.style.background = '#f59e0b';
    dot.style.animation = 'none';
    if (autoRefreshInterval) { clearInterval(autoRefreshInterval); autoRefreshInterval = null; }
  } else {
    await fetch('/api/resume', {method:'POST'});
    sessionStopped = false;
    btn.textContent = '⏹ Stop Session';
    btn.classList.remove('stopped');
    dot.style.background = '#34d399';
    dot.style.animation = '';
    autoRefreshInterval = setInterval(refresh, 5000);
  }
  refresh();
}

async function exitApp() {
  if (confirm('Exit Productivity Policeman? The monitor will stop and the server will shut down.')) {
    await fetch('/api/exit', {method:'POST'});
    document.body.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100vh;font-family:DM Sans,sans-serif;color:#6b7094;background:#13141f;font-size:1rem;">Session ended. You may close this tab.</div>';
  }
}

async function refresh() {
  try {
    const r = await fetch('/api/data');
    const d = await r.json();

    document.getElementById('updated-time').textContent = new Date().toLocaleTimeString();
    document.getElementById('total-time').textContent   = fmt(d.total_time);
    document.getElementById('sessions-logged').textContent = d.sessions_logged || d.app_switches;
    document.getElementById('app-switches').textContent = d.app_switches;
    document.getElementById('apps-count').textContent   = d.top_apps.length;
    document.getElementById('top-app').textContent      = d.top_apps.length ? d.top_apps[0][0] : '—';
    document.getElementById('urls-count').textContent   = d.tab_sessions.filter(t=>t.url).length;

    // Build app color map from top_apps order
    appColorMap = {};
    d.top_apps.forEach(([name], i) => { appColorMap[name] = COLORS[i % COLORS.length]; });

    drawDonut(d.top_apps, d.total_time);
    drawHBars(d.top_apps);
    drawTimeline(d.events || []);
    drawTabs(d.tab_sessions);
    drawSessions(d.events || []);
    drawURLTable(d.tab_sessions || []);
  } catch(e) {
    console.warn('Fetch failed', e);
  }
}

refresh();
autoRefreshInterval = setInterval(refresh, 5000);
</script>
</body>
</html>"""


# ── Dashboard server ──────────────────────────────────────────────────────────

def _build_api_payload() -> dict:
    with _lock:
        app_time      = dict(_state["app_time"])
        tab_time      = dict(_state["tab_time"])
        switches      = _state["app_switches"]
        session_start = _state["session_start"]

    top_apps = sorted(app_time.items(), key=lambda x: x[1], reverse=True)
    tab_sessions = [
        {"app": k[0], "title": k[1], "url": "", "duration": round(v, 2)}
        for k, v in sorted(tab_time.items(), key=lambda x: x[1], reverse=True)
    ]
    # Enrich tab_sessions with URLs from recent events
    with _lock:
        events = list(_state["events"])
    url_map = {}
    for e in events:
        key = (e["app_name"], e["tab_title"])
        if e["tab_url"] and key not in url_map:
            url_map[key] = e["tab_url"]
    for ts in tab_sessions:
        ts["url"] = url_map.get((ts["app"], ts["title"]), "")

    with _lock:
        events_snapshot = list(_state["events"])

    return {
        "total_time":      round(sum(app_time.values()), 1),
        "app_switches":    switches,
        "sessions_logged": len(events_snapshot),
        "session_start":   session_start,
        "top_apps":        [[k, round(v, 1)] for k, v in top_apps],
        "tab_sessions":    tab_sessions,
        "events":          events_snapshot,
    }


if FLASK_AVAILABLE:
    flask_app = Flask(__name__)

    @flask_app.route("/")
    def dashboard():
        return render_template_string(DASHBOARD_HTML)

    @flask_app.route("/api/data")
    def api_data():
        return jsonify(_build_api_payload())

    @flask_app.route("/api/stop", methods=["POST"])
    def api_stop():
        with _lock:
            _state["paused"] = True
        return jsonify({"status": "paused"})

    @flask_app.route("/api/resume", methods=["POST"])
    def api_resume():
        with _lock:
            _state["paused"] = False
        return jsonify({"status": "running"})

    @flask_app.route("/api/exit", methods=["POST"])
    def api_exit():
        def _shutdown():
            time.sleep(0.3)
            os._exit(0)
        threading.Thread(target=_shutdown, daemon=True).start()
        return jsonify({"status": "exiting"})

    def _run_server() -> None:
        flask_app.run(host="localhost", port=DASHBOARD_PORT, debug=False, use_reloader=False)

else:
    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                body = DASHBOARD_HTML.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/api/data":
                body = json.dumps(_build_api_payload()).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            body = b""
            if self.path == "/api/stop":
                with _lock:
                    _state["paused"] = True
                body = b'{"status":"paused"}'
            elif self.path == "/api/resume":
                with _lock:
                    _state["paused"] = False
                body = b'{"status":"running"}'
            elif self.path == "/api/exit":
                body = b'{"status":"exiting"}'
                threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    def _run_server() -> None:
        HTTPServer(("localhost", DASHBOARD_PORT), _Handler).serve_forever()


# ── Entry point ───────────────────────────────────────────────────────────────

def _on_exit() -> None:
    with _lock:
        n = len(_state["events"])
    print(f"\nSession ended  •  {n} events logged to {SESSION_LOG}")


def main() -> None:
    import webbrowser
    server_thread = threading.Thread(target=_run_server, daemon=True, name="dashboard")
    server_thread.start()

    # Give the server a moment to start, then open the dashboard
    def _open_browser():
        time.sleep(1.5)
        webbrowser.open(f"http://localhost:{DASHBOARD_PORT}")
    threading.Thread(target=_open_browser, daemon=True).start()

    try:
        monitor_loop()
    except KeyboardInterrupt:
        _on_exit()
        sys.exit(0)


if __name__ == "__main__":
    main()
