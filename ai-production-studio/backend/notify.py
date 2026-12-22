"""A Mac notification when a production is ready or stopped, so nobody has to keep checking.

Runs one approved program, /usr/bin/osascript, with a fixed script; the title and text go in as separate
arguments (never inside the script), so a production's name cannot become a command. Nothing leaves the
computer. Off on other systems, and can be turned off in the settings.
"""
import os
import subprocess
import sys
from typing import List

from . import config, security

OSASCRIPT = "/usr/bin/osascript"
SCRIPT = ["on run argv", 'display notification (item 2 of argv) with title (item 1 of argv) sound name "Glass"',
          "end run"]
sent: List[dict] = []   # what was sent in this run (the tests read it)


def enabled() -> bool:
    return (config.load_settings().get("notifications") or {}).get("enabled", True) is not False


def _clean(s: str, n: int) -> str:
    return " ".join(str(s or "").split())[:n]


def send(title: str, text: str) -> bool:
    title, text = _clean(title, 80), _clean(text, 200)
    sent.append({"title": title, "text": text})
    if not enabled():
        return False
    if os.environ.get("STUDIO_NO_NOTIFY") or sys.platform != "darwin" or not os.path.exists(OSASCRIPT):
        security.audit("system", "notify", title, {"text": text, "shown": False})   # no Mac to show it on
        return False
    args = [OSASCRIPT] + [a for line in SCRIPT for a in ("-e", line)] + [title, text]
    try:
        subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=10, check=False)
        security.audit("system", "notify", title, {"text": text, "shown": True})
        return True
    except Exception as e:  # noqa: BLE001 — a notification is a courtesy; the production is done either way
        security.audit("system", "notify", title, {"error": str(e)}, ok=False)
        return False


def production_done(name: str, seconds: float = 0) -> bool:
    took = ""
    if seconds and seconds > 60:
        m = round(seconds / 60)
        took = f" (לקח {m // 60} ש׳ ו־{m % 60} דק׳)" if m >= 60 else f" (לקח {m} דק׳)"
    return send("🎬 הסרט מוכן", f"״{name}״ מוכן לצפייה ולהורדה{took}")


def production_stopped(name: str, why: str) -> bool:
    return send("⚠️ ההפקה נעצרה", f"״{name}״: {why}")
