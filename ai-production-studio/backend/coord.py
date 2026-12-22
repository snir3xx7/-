"""Taking turns with the user's AI studio (ai-video-agent, port 8770) on the same computer.

Both programs render with the same ComfyUI and the same memory. Each one leaves a small note in
~/.local-ai-busy/ while it renders (who, which process, since when), and before a heavy render each
waits while the other's note is there. A note from a process that is gone, or older than MAX_AGE,
counts as nothing, so a crash never blocks the other program for good.
"""
import json
import os
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

DIR = Path(os.path.expanduser("~/.local-ai-busy"))
MINE = "studio"
OTHER = "aistudio"
MAX_AGE = 4 * 3600
MAX_WAIT = 3 * 3600


def _alive(pid: int) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except Exception:  # noqa: BLE001
        return False


def busy(who: str = OTHER) -> Optional[Dict[str, Any]]:
    """The other program's note, if it is rendering right now."""
    try:
        d = json.loads((DIR / f"{who}.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — no note, or half-written: not busy
        return None
    if not _alive(d.get("pid") or 0) or time.time() - float(d.get("since") or 0) > MAX_AGE:
        return None
    return d


def wait_turn(log: Callable[[str], None], cancelled: Callable[[], bool], step: float = 10.0,
              max_wait: float = MAX_WAIT, on_wait: Optional[Callable[[Dict[str, Any]], None]] = None) -> float:
    """Wait while the AI studio renders. Returns the seconds waited."""
    t0 = time.time()
    said = False
    while True:
        b = busy()
        if not b or cancelled() or time.time() - t0 > max_wait:
            if said and b and not cancelled():
                log("הסטודיו AI עדיין עובד — ממשיך בכל זאת אחרי זמן ההמתנה המרבי")
            return time.time() - t0
        if not said:
            log("⏳ הסטודיו AI מרנדר עכשיו (" + str(b.get("what") or "יצירה") + ") — ממתין שיסיים כדי לא למלא את הזיכרון")
            said = True
            if on_wait:
                on_wait(b)
        time.sleep(step)


def mark(what: str) -> None:
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = DIR / f".{MINE}.tmp"
        tmp.write_text(json.dumps({"pid": os.getpid(), "what": what, "since": time.time()}, ensure_ascii=False),
                       encoding="utf-8")
        tmp.replace(DIR / f"{MINE}.json")
    except Exception:  # noqa: BLE001 — a courtesy to the other program; the render goes on either way
        pass


def clear() -> None:
    try:
        (DIR / f"{MINE}.json").unlink()
    except Exception:  # noqa: BLE001
        pass
