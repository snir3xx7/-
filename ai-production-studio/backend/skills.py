"""Studio skill catalog (separate from Claude Code's own skills).

* Import goes to an inactive review area first.
* Text-only by default: code files are stored for review but NEVER executed,
  no dependencies are installed, no hooks run. Approving an import is not
  approval to run code.
* Versions are kept; disable, remove and roll back are supported.
* Export to a project's .claude/skills folder is an explicit user action.
"""
import hashlib
import json
import re
import shutil
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, db, projects, security

MAX_BYTES = 512 * 1024
CODE_EXT = {".py", ".js", ".ts", ".sh", ".rb", ".go", ".rs", ".mjs", ".cjs", ".ps1", ".bat", ".exe", ".bin"}


def _parse_frontmatter(text: str) -> Dict[str, Any]:
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
    meta: Dict[str, Any] = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip().strip("'\"")
    return meta


def analyze(text: str, files: Dict[str, str]) -> Dict[str, Any]:
    meta = _parse_frontmatter(text)
    tools_req = meta.get("allowed-tools") or meta.get("tools") or ""
    needs_net = bool(re.search(r"https?://|curl |wget |fetch\(|requests\.|WebFetch|WebSearch", text + "".join(files.values())))
    code = [f for f in files if Path(f).suffix.lower() in CODE_EXT]
    deps = [f for f in files if Path(f).name in ("requirements.txt", "package.json", "pyproject.toml", "Gemfile")]
    hooks = bool(re.search(r"\bhooks?\b", text, re.I))
    return {"name": meta.get("name", ""), "description": meta.get("description", ""),
            "license": meta.get("license", "לא צוין"), "tools_requested": tools_req, "needs_network": needs_net,
            "code_files": code, "dependency_files": deps, "mentions_hooks": hooks,
            "policy_he": "סקיל טקסטואלי בלבד יופעל. קבצי קוד, תלויות ו־hooks נשמרים לעיון ואינם מורצים."}


def list_skills() -> List[Dict[str, Any]]:
    out = []
    for r in db.q("SELECT * FROM skills ORDER BY updated DESC"):
        d = db.jload(r["data"], {})
        d["state"] = r["state"]
        out.append(d)
    return out


def _store(sid: str, version: str, text: str, files: Dict[str, str], area: str) -> Path:
    base = security.safe_join(config.SKILLS_DIR, "versions", sid, version)
    base.mkdir(parents=True, exist_ok=True)
    (base / "SKILL.md").write_text(text, "utf-8")
    for name, content in files.items():
        safe = security.sanitize_filename(name)
        (base / (safe + ".txt")).write_text(content, "utf-8")  # stored as inert text
    return base


def import_text(text: str, source: str, files: Optional[Dict[str, str]] = None, version: str = "") -> Dict[str, Any]:
    if len(text.encode()) > MAX_BYTES:
        raise ValueError("SKILL.md גדול מדי")
    files = files or {}
    info = analyze(text, files)
    name = re.sub(r"[^a-z0-9\-]", "-", (info["name"] or "skill").lower())[:60].strip("-") or "skill"
    version = version or hashlib.sha256(text.encode()).hexdigest()[:12]
    row = db.q1("SELECT * FROM skills WHERE id=?", (name,))
    data = db.jload(row["data"], {}) if row else {"id": name, "versions": [], "active_version": None}
    if not any(v["version"] == version for v in data["versions"]):
        _store(name, version, text, files, "review")
        data["versions"].append({"version": version, "source": source, "imported": db.now(), **info})
    data.update({"name": info["name"] or name, "description": info["description"], "source": source,
                 "review_version": version})
    state = row["state"] if row and row["state"] == "active" else "review"
    if row:
        db.x("UPDATE skills SET data=?, state=?, updated=? WHERE id=?", (db.jdump(data), state, db.now(), name))
    else:
        db.x("INSERT INTO skills(id,data,state,updated) VALUES(?,?,?,?)", (name, db.jdump(data), state, db.now()))
    security.audit("user", "skill.import_review", name, {"source": source, "version": version})
    return {**data, "state": state, "text": text}


def fetch_url(url: str) -> Dict[str, Any]:
    u = urllib.parse.urlparse(url)
    if u.scheme != "https":
        raise ValueError("רק https")
    if u.hostname == "github.com" and "/blob/" in u.path:
        parts = u.path.split("/")
        url = f"https://raw.githubusercontent.com/{parts[1]}/{parts[2]}/{parts[4]}/{'/'.join(parts[5:])}"
    req = urllib.request.Request(url, headers={"User-Agent": "local-studio-skill-review"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("הקובץ גדול מדי")
    text = data.decode("utf-8", "replace")
    security.audit("user", "skill.fetch", url, {"bytes": len(data)})
    m = re.search(r"/([0-9a-f]{7,40})/", url)
    return import_text(text, url, version=m.group(1) if m else "")


def search_web(term: str) -> List[Dict[str, Any]]:
    q = urllib.parse.quote(f"{term} SKILL.md in:readme,description")
    req = urllib.request.Request(f"https://api.github.com/search/repositories?q={q}&per_page=15",
                                 headers={"User-Agent": "local-studio-skill-search",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read().decode())
    security.audit("user", "skill.search_web", term, {"results": len(data.get("items", []))})
    return [{"repo": i["full_name"], "url": i["html_url"], "stars": i.get("stargazers_count"),
             "license": (i.get("license") or {}).get("spdx_id") or "לא ידוע", "description": i.get("description"),
             "updated": i.get("pushed_at")} for i in data.get("items", [])]


def search_local(term: str) -> List[Dict[str, Any]]:
    t = term.lower()
    res = []
    for s in list_skills():
        hay = (s.get("name", "") + " " + (s.get("description") or "")).lower()
        if t in hay:
            res.append(s)
    for p in sorted((config.SKILLS_DIR / "catalog").glob("*/SKILL.md")) if (config.SKILLS_DIR / "catalog").exists() else []:
        text = p.read_text("utf-8", "replace")
        if t in text.lower():
            res.append({"id": p.parent.name, "catalog_path": str(p), **analyze(text, {})})
    return res


def read_version(sid: str, version: str) -> Dict[str, Any]:
    base = security.safe_join(config.SKILLS_DIR, "versions", sid, version)
    files = {p.name: p.read_text("utf-8", "replace")[:20000] for p in base.iterdir() if p.is_file()}
    return {"files": files}


def set_state(sid: str, action: str, version: Optional[str] = None) -> Dict[str, Any]:
    row = db.q1("SELECT * FROM skills WHERE id=?", (sid,))
    if not row:
        raise KeyError(sid)
    data = db.jload(row["data"], {})
    state = row["state"]
    if action == "approve":
        v = version or data.get("review_version")
        data["active_version"] = v
        state = "active"
    elif action == "disable":
        state = "disabled"
    elif action == "enable":
        if not data.get("active_version"):
            raise ValueError("אין גרסה מאושרת")
        state = "active"
    elif action == "rollback":
        if not version or not any(v["version"] == version for v in data["versions"]):
            raise ValueError("גרסה לא קיימת")
        data["active_version"] = version
    elif action == "remove":
        db.x("DELETE FROM skills WHERE id=?", (sid,))
        security.audit("user", "skill.remove", sid)
        return {"id": sid, "state": "removed"}
    db.x("UPDATE skills SET data=?, state=?, updated=? WHERE id=?", (db.jdump(data), state, db.now(), sid))
    security.audit("user", "skill." + action, sid, {"version": data.get("active_version")})
    return {**data, "state": state}


def get_active_text(sid: str) -> Optional[str]:
    row = db.q1("SELECT * FROM skills WHERE id=? AND state='active'", (sid,))
    if not row:
        return None
    data = db.jload(row["data"], {})
    p = security.safe_join(config.SKILLS_DIR, "versions", sid, data["active_version"], "SKILL.md")
    return p.read_text("utf-8") if p.exists() else None


def export_to_project(sid: str, pid: str) -> str:
    """Explicit export to <project>/.claude/skills/<name>/SKILL.md only.
    Never touches ~/.claude or any global setting."""
    text = get_active_text(sid)
    if not text:
        raise ValueError("הסקיל אינו פעיל")
    dst = projects.project_dir(pid) / ".claude" / "skills" / sid
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "SKILL.md").write_text(text, "utf-8")
    security.audit("user", "skill.export_project", sid, {"project": pid})
    return str(dst / "SKILL.md")
