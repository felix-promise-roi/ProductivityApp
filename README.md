# 🚔 Productivity Policeman

A lightweight, privacy-first Mac activity monitor that tracks how you spend your time across apps and browser tabs — and displays it in a live local dashboard.

All data stays on your machine. Nothing is ever sent to the internet.

---

## What It Does

Productivity Policeman runs quietly in the background and polls your active window every 3 seconds. It logs which app you're using, how long you spend in it, and — for supported browsers — which tab is open and what URL you're on.

A live dashboard at `http://localhost:8080` gives you a real-time view of your session.

### Dashboard features

- **Stat cards** — total time tracked, sessions logged, app switches, apps tracked, top app, and URLs visited
- **Donut chart** — time distribution across apps with a color-coded legend
- **Horizontal bar chart** — top apps ranked by duration
- **Activity timeline** — 10-minute bucket view of activity over the session
- **Browser tab breakdown** — time spent per tab with URL
- **Browser URLs table** — visit count and total time per domain
- **Sessions log** — full chronological log of every window session with timestamp, app, title, and duration
- **Stop / Resume** — pause tracking without closing the app
- **Exit** — shut down the monitor and server cleanly

### Supported browsers for tab tracking

- Safari
- Google Chrome
- Brave Browser
- Microsoft Edge

---

## Installation

### Option 1 — DMG (recommended)

1. Download `Productivity Policeman.dmg`
2. Open the DMG and drag **Productivity Policeman** to your Applications folder
3. Double-click the app to launch it
4. macOS will warn you it's from an unidentified developer — right-click the app and choose **Open**, then confirm
5. Your browser will open automatically to `http://localhost:8080`

### Option 2 — Run from source

**Requirements:** Python 3.9+

```bash
# Install dependency (optional but recommended for better server performance)
pip3 install flask

# Run
python3 activity_monitor.py
```

Then open `http://localhost:8080` in your browser.

---

## Permissions

On first launch, macOS will ask for two permissions — both are required for the app to work:

- **Accessibility access** — allows the app to read the name of the active window
- **Automation access** — allows the app to query Safari, Chrome, and Brave for the current tab title and URL

You can grant these in **System Settings → Privacy & Security → Accessibility** and **Automation**.

---

## Data & Privacy

- All activity data is stored locally in a `logs/` folder next to the app (or in the app's working directory when run from source)
- Each session creates a new CSV file named `session_YYYYMMDD_HHMMSS.csv`
- No data is transmitted over the internet
- The dashboard is only accessible from your own machine at `localhost` — it cannot be reached by anyone else

---

## How to Stop the App

- **Pause tracking:** Click **⏹ Stop Session** in the dashboard header. Click **▶ Resume Session** to continue.
- **Shut down completely:** Click **✕ Exit** in the dashboard header, or quit the app from your Dock / menu bar.

---

## Known Limitations

- **macOS only** — a Windows version exists separately using the same dashboard
- **Firefox** is not supported for tab tracking due to platform restrictions
- The app is not notarized with Apple, so Gatekeeper will warn on first open — use right-click → Open to bypass
- If port 8080 is already in use, the app will fail to start. Free the port with: `lsof -ti :8080 | xargs kill -9`

---

## Roadmap

- **End-of-session summary** — a recap page showing focus quality, top apps, top sites, and a qualitative label (e.g. "Deep focus", "Communication-heavy", "Scattered") when you click Stop
- PDF/text export of session summaries
- Historical session comparison

---

## Building from Source

Requirements: Python 3.9+, `pip3 install flask py2app`

```bash
bash build_app.sh
```

Output:
- `dist/Productivity Policeman.app` — double-click to run
- `dist/Productivity Policeman.dmg` — share this file

---

## License

Personal use. Not affiliated with Apple.