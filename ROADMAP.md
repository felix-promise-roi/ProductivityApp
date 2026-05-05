# Productivity Policeman — Feature Roadmap

---

## Feature 1: End-of-Session Summary Page
**Status:** Planned

When the user clicks **Stop**, show a summary page (or modal) recapping what happened during that session.

### What it should include
- Total time tracked
- Time breakdown by app (top 5, with percentages)
- Time breakdown by website/domain (top 5)
- Number of app switches (focus fragmentation indicator)
- Most visited tab names (e.g. "Linear – Sprint Board", "Gmail", "Figma")
- A simple qualitative label derived from the data, e.g.:
  - "Deep focus session" — few switches, long stretches in one app
  - "Communication-heavy" — significant time in email/Slack/messaging
  - "Scattered" — high switch count, many short bursts

### Implementation notes
- Triggered on `POST /api/stop` response in the dashboard
- Read the rows for the current `session_id` and compute stats client-side
- Show as a full-screen overlay or a dedicated `/summary` route in React
- Should be dismissible (returns to normal dashboard view)
- Could optionally be exported as a PDF or copied as plain text

---
