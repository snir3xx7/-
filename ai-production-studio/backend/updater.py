"""Update the studio from inside the app — no Terminal window.

"Check" asks api.github.com (public repo, no login, nothing about the projects is sent) which version is the
latest and what is new. "Update" runs the studio's own Update-Studio.command with one fixed argument
(--from-app): it backs up the code, swaps in the new version, keeps studio-data/.venv, and starts the studio
again in the background. Nothing runs unless the user pressed the button.
"""
import json
import os
import subprocess
import urllib.request
from typing import Any, Dict, List

from . import config, security

REPO = "snir3xx7/-"
BRANCH = "claude/wonderful-franklin-gelian"
SUB = "ai-production-studio"
SCRIPT = config.APP_DIR / "Update-Studio.command"
STATE = config.APP_DIR / ".update-state"


def current() -> str:
    try:
        return STATE.read_text().strip()
    except OSError:
        return ""


def _get(url: str) -> Any:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "studio-updater"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def summarize(commits: List[Dict[str, Any]], zips: List[Dict[str, Any]], cur: str) -> Dict[str, Any]:
    if not isinstance(commits, list) or not commits or not isinstance(zips, list) or not zips:
        raise ValueError("unexpected answer")
    latest = commits[0]["sha"]
    ready = zips[0]["commit"]["committer"]["date"] >= commits[0]["commit"]["committer"]["date"]
    notes = []
    for c in commits:
        if c["sha"] == cur:
            break
        msg = c["commit"]["message"]
        he = [l[3:].strip() for l in msg.splitlines() if l.startswith("HE:")]
        notes.append({"date": c["commit"]["author"]["date"][:10], "text": he[0] if he else msg.splitlines()[0]})
    return {"current": cur[:7], "latest": latest[:7], "has_update": latest != cur, "ready": ready,
            "notes": notes[:15], "more": max(0, len(notes) - 15)}


def check() -> Dict[str, Any]:
    base = f"https://api.github.com/repos/{REPO}/commits?sha={BRANCH}"
    try:
        commits = _get(f"{base}&path={SUB}&per_page=30")
        zips = _get(f"{base}&path={SUB}.zip&per_page=1")
        out = summarize(commits, zips, current())
    except Exception:
        return {"ok": False, "he": "לא הצלחתי לבדוק עדכונים (אין אינטרנט, או GitHub לא עונה). לא שונה דבר."}
    security.audit("user", "update.check", out["latest"], {"has_update": out["has_update"]})
    return {"ok": True, "source": f"github.com/{REPO} (ענף {BRANCH})", "size": "פחות מ־2MB",
            "kept": "studio-data (הפרויקטים), .venv, frontend/node_modules", "backup": ".backups (3 האחרונים)", **out}


def apply() -> Dict[str, Any]:
    if not SCRIPT.is_file() or SCRIPT.is_symlink():
        return {"ok": False, "he": "קובץ העדכון Update-Studio.command חסר בתיקיית האולפן."}
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    out = open(config.LOGS_DIR / "update.log", "ab")
    env = dict(os.environ, STUDIO_DATA=str(config.DATA_DIR), STUDIO_PORT=str(config.PORT))
    # its own session: it outlives this server, which it stops before swapping the files
    proc = subprocess.Popen(["/bin/bash", str(SCRIPT), "--from-app"], cwd=str(config.APP_DIR), env=env,
                            stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    security.audit("user", "update.apply", str(SCRIPT), {"pid": proc.pid})
    return {"ok": True, "he": "מעדכן… האולפן ייכבה לכמה שניות ויעלה מחדש לבד."}
