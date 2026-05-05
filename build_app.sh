#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# build_app.sh  —  One-command build for Productivity Policeman
#
# Output:
#   dist/Productivity Policeman.app   (double-click to run)
#   dist/Productivity Policeman.dmg   (share / distribute this)
#
# Requirements:  Python 3.9+, Node.js / npm
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

APP_NAME="Productivity Policeman"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

cd "$SCRIPT_DIR"

# ── 1. Build the React dashboard ─────────────────────────────────────────────
echo "▶  Building React dashboard…"
npm --prefix activity-dashboard install --silent
npm --prefix activity-dashboard run build

# Vite outputs to activity-dashboard/dist/ — rename to dashboard/ for py2app
rm -rf dashboard
cp -r activity-dashboard/dist dashboard
echo "   React build → dashboard/"

# ── 2. Install py2app ─────────────────────────────────────────────────────────
echo "▶  Installing py2app…"
pip3 install --quiet py2app

# ── 3. Build the .app ────────────────────────────────────────────────────────
echo "▶  Building .app bundle…"
rm -rf build dist
python3 setup.py py2app --quiet
echo "   Built: dist/$APP_NAME.app"

# ── 4. Create the .dmg ───────────────────────────────────────────────────────
echo "▶  Creating .dmg…"
DMG="dist/$APP_NAME.dmg"

# Make a staging folder that includes the app and a symlink to /Applications
# so users see the standard "drag here to install" layout.
STAGING="$(mktemp -d)"
cp -r "dist/$APP_NAME.app" "$STAGING/"
ln -s /Applications "$STAGING/Applications"

hdiutil create \
    -volname  "$APP_NAME" \
    -srcfolder "$STAGING" \
    -ov \
    -format   UDZO \
    "$DMG" \
    2>/dev/null

rm -rf "$STAGING"
echo "   Created: $DMG"

# ── 5. Clean up intermediate build artefacts ─────────────────────────────────
rm -rf build dashboard

# ── Done ──────────────────────────────────────────────────────────────────────
echo ""
echo "✅  Done!"
echo ""
echo "   App:  dist/$APP_NAME.app"
echo "   DMG:  dist/$APP_NAME.dmg"
echo ""
echo "   To install locally:   cp -r \"dist/$APP_NAME.app\" /Applications/"
echo "   To distribute:        share dist/$APP_NAME.dmg"
