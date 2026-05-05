"""
py2app build configuration for Productivity Policeman.

Usage (handled automatically by build_app.sh):
    python3 setup.py py2app
"""

from setuptools import setup

APP     = ["activity_monitor.py"]
OPTIONS = {
    # ── Python dependencies ───────────────────────────────────────────────────
    "includes": [
        "csv", "json", "os", "signal", "subprocess",
        "sys", "threading", "time",
        "http.server", "socketserver", "urllib.parse",
        "collections", "pathlib", "datetime", "typing",
    ],
    "packages": ["flask"] ,          # bundled only if flask is installed

    # ── App metadata (written into Info.plist) ────────────────────────────────
    "plist": {
        "CFBundleName":               "Productivity Policeman",
        "CFBundleDisplayName":        "Productivity Policeman",
        "CFBundleIdentifier":         "com.yourcompany.ProductivityPoliceman",
        "CFBundleVersion":            "1.0.0",
        "CFBundleShortVersionString": "1.0",

        # Run as background app — no Dock icon, no GUI window
        "LSUIElement":        True,   # hides from Dock, keeps menu bar
        "LSBackgroundOnly":   False,  # allow menu bar presence
        "NSHighResolutionCapable": True,

        # Privacy usage descriptions shown in System Settings
        "NSAccessibilityUsageDescription":
            "Productivity Policeman reads window titles to track which task "
            "you are working on.",
        "NSAppleEventsUsageDescription":
            "Productivity Policeman reads the active URL and tab title from "
            "your browser to track time spent on each website.",

        "CFBundleURLTypes": [],
    },

    # ── Build options ─────────────────────────────────────────────────────────
    "argv_emulation": False,
    "strip":          True,
    "semi_standalone": False,
    "site_packages":  True,
    "iconfile":       "AppIcon.icns" if __import__("os").path.exists("AppIcon.icns") else None,
}

setup(
    app=APP,
    options={"py2app": OPTIONS},
    setup_requires=["py2app"],
)
