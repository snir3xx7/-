"""Limited macOS bridge: a short list of predefined actions only.

* open the project folder in Finder
* open a project output in its default app
* reveal a file in Finder

Paths must be inside the studio data folder or a folder the user explicitly
allowed. No free shell, no mouse/keyboard control, no screen/clipboard/mail.
"""
import platform
from pathlib import Path
from typing import Any, Dict

from . import config, projects, security, tools


def _check(path: Path) -> Path:
    allowed = [config.DATA_DIR] + [Path(p) for p in config.load_settings().get("allowed_folders") or []]
    if not any(security.is_within(a, path) for a in allowed):
        raise security.PathError("הנתיב מחוץ לתיקיות המאושרות")
    if not path.exists():
        raise FileNotFoundError("הקובץ לא קיים")
    return path


def act(action: str, pid: str, rel: str = "") -> Dict[str, Any]:
    if action == "open_folder":
        target = projects.project_dir(pid)
        args = ["open", str(_check(target))]
    elif action in ("open_file", "reveal"):
        target = security.safe_join(projects.project_dir(pid), rel) if not rel.startswith("projects/") else \
            security.safe_join(config.DATA_DIR, rel)
        _check(target)
        args = ["open", "-R", str(target)] if action == "reveal" else ["open", str(target)]
    else:
        raise ValueError("פעולה לא מוגדרת")
    if platform.system() != "Darwin":
        security.audit("user", "bridge." + action, str(target), {"skipped": "not macOS"}, ok=False)
        return {"ok": False, "error": "הגשר ל־Finder פועל רק כשהשרת רץ על macOS.", "path": str(target)}
    rc, _, err = tools.run(["/usr/bin/open"] + args[1:], timeout=20, actor="bridge")
    return {"ok": rc == 0, "error": err.strip() if rc else "", "path": str(target)}
