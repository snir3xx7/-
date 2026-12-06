import React, { useEffect, useState } from "react";
import { api, when } from "../api";
import { Badge, Modal, run } from "../ui";

export default function Skills() {
  const [list, setList] = useState<any[]>([]);
  const [term, setTerm] = useState("");
  const [res, setRes] = useState<any>(null);
  const [url, setUrl] = useState("");
  const [paste, setPaste] = useState("");
  const [review, setReview] = useState<any>(null);
  const [projects, setProjects] = useState<any[]>([]);
  const load = async () => {
    setList(await api.get("/api/skills"));
    setProjects(await api.get("/api/projects"));
  };
  useEffect(() => {
    load();
  }, []);
  const openReview = async (s: any, v?: string) => {
    const ver = v || s.review_version || s.active_version;
    const files = await api.get(`/api/skills/${s.id}/versions/${ver}`);
    setReview({ s, ver, files: files.files, info: s.versions.find((x: any) => x.version === ver) });
  };
  const imported = async (r: any) => {
    if (r) {
      await load();
      openReview(r, r.review_version);
    }
  };
  return (
    <div className="col">
      <h2>קטלוג סקילים של האולפן</h2>
      <div className="note">
        נפרד מהסקילים של Claude Code. ייבוא נכנס לאזור סקירה לא פעיל. נתמכים סקילים טקסטואליים בלבד: קוד, תלויות ו־hooks נשמרים לעיון ולא מורצים. אישור ייבוא אינו אישור להרצת קוד.
      </div>
      <div className="grid2">
        <div className="panel">
          <h3>חיפוש</h3>
          <div className="row">
            <input className="grow" aria-label="חיפוש סקיל" value={term} onChange={(e) => setTerm(e.target.value)} placeholder="למשל: storyboard" />
            <button onClick={async () => setRes(await run(api.post("/api/skills/search", { term })))}>חפש מקומית</button>
            <button onClick={async () => {
              if (!confirm(`חיפוש ברשת ישלח את המונח "${term}" ל־api.github.com. להמשיך?`)) return;
              setRes(await run(api.post("/api/skills/search", { term, web: true })));
            }}>חפש ברשת (GitHub)</button>
          </div>
          {res && (
            <div style={{ marginTop: 8 }}>
              {res.network_he && <div className="muted">{res.network_he}</div>}
              {res.results.length === 0 && <div className="muted">אין תוצאות.</div>}
              {res.results.map((r: any, i: number) => (
                <div key={i} className="panel" style={{ marginBottom: 6 }}>
                  <b>{r.repo || r.name || r.id}</b> {r.stars != null && <span className="muted">★{r.stars} · רישיון {r.license}</span>}
                  <div className="muted">{r.description}</div>
                  {r.url && <a href={r.url} target="_blank" rel="noreferrer">{r.url}</a>}
                  <div className="muted">לייבוא: הדבק קישור ישיר ל־SKILL.md בשדה למטה.</div>
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="panel">
          <h3>ייבוא לסקירה</h3>
          <div className="row">
            <input className="grow" dir="ltr" aria-label="קישור ל-SKILL.md" placeholder="https://github.com/.../SKILL.md" value={url} onChange={(e) => setUrl(e.target.value)} />
            <button disabled={!url.startsWith("https://")} onClick={async () => imported(await run(api.post("/api/skills/import", { url }), "יובא לאזור סקירה"))}>ייבא מקישור</button>
          </div>
          <textarea rows={5} dir="ltr" aria-label="הדבקת SKILL.md" placeholder={"---\nname: my-skill\ndescription: ...\n---\n..."} value={paste} onChange={(e) => setPaste(e.target.value)} />
          <button disabled={!paste.trim()} onClick={async () => { await imported(await run(api.post("/api/skills/import", { text: paste }), "יובא לאזור סקירה")); setPaste(""); }}>ייבא טקסט</button>
        </div>
      </div>
      <div className="panel">
        <h3>סקילים</h3>
        <table>
          <thead><tr><th>שם</th><th>מצב</th><th>גרסה פעילה</th><th>מקור</th><th></th></tr></thead>
          <tbody>
            {list.map((s) => (
              <tr key={s.id}>
                <td><b>{s.name}</b><div className="muted">{s.description}</div></td>
                <td><Badge s={s.state === "review" ? "waiting" : s.state} /> {s.state === "review" ? "בסקירה (לא פעיל)" : ""}</td>
                <td className="mono">{s.active_version || "—"}</td>
                <td className="mono" style={{ maxWidth: 260, overflow: "hidden" }}>{s.source}</td>
                <td className="row small">
                  <button onClick={() => openReview(s)}>סקירה</button>
                  {s.state === "active" && <button onClick={async () => { await run(api.post(`/api/skills/${s.id}/disable`, {})); load(); }}>השבת</button>}
                  {s.state === "disabled" && <button onClick={async () => { await run(api.post(`/api/skills/${s.id}/enable`, {})); load(); }}>הפעל</button>}
                  {s.versions.length > 1 && (
                    <select aria-label="חזרה לגרסה" value="" onChange={async (e) => { await run(api.post(`/api/skills/${s.id}/rollback`, { version: e.target.value }), "הוחזר לגרסה"); load(); }}>
                      <option value="">חזור לגרסה…</option>
                      {s.versions.map((v: any) => <option key={v.version} value={v.version}>{v.version} ({when(v.imported)})</option>)}
                    </select>
                  )}
                  {s.state === "active" && (
                    <select aria-label="ייצוא לפרויקט" value="" onChange={async (e) => {
                      if (!e.target.value) return;
                      if (!confirm("לייצא ל־.claude/skills בתוך תיקיית הפרויקט? ההגדרות הגלובליות שלך לא ישתנו.")) return;
                      const r: any = await run(api.post(`/api/skills/${s.id}/export`, { project_id: e.target.value }));
                      if (r) alert("נכתב: " + r.path);
                    }}>
                      <option value="">ייצא ל־.claude/skills בפרויקט…</option>
                      {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </select>
                  )}
                  <button className="danger" onClick={async () => { if (confirm("להסיר את הסקיל?")) { await run(api.post(`/api/skills/${s.id}/remove`, { confirm: true })); load(); } }}>הסר</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {review && (
        <Modal title={`סקירה: ${review.s.name} · ${review.ver}`} wide onClose={() => setReview(null)}>
          <table>
            <tbody>
              <tr><td>מקור</td><td className="mono">{review.info?.source}</td></tr>
              <tr><td>מזהה גרסה</td><td className="mono">{review.ver}</td></tr>
              <tr><td>רישיון</td><td>{review.info?.license}</td></tr>
              <tr><td>כלים שמבוקשים</td><td>{review.info?.tools_requested || "—"}</td></tr>
              <tr><td>זקוק לרשת?</td><td>{review.info?.needs_network ? "כן — מוזכרים קישורים/פעולות רשת" : "לא זוהה"}</td></tr>
              <tr><td>קבצי קוד</td><td>{review.info?.code_files?.join(", ") || "אין"} {review.info?.code_files?.length ? "(לא יורצו)" : ""}</td></tr>
              <tr><td>קבצי תלות</td><td>{review.info?.dependency_files?.join(", ") || "אין"}</td></tr>
              <tr><td>hooks</td><td>{review.info?.mentions_hooks ? "מוזכרים — לא יופעלו" : "לא"}</td></tr>
            </tbody>
          </table>
          <div className="note">{review.info?.policy_he}</div>
          {Object.entries(review.files).map(([k, v]: any) => (
            <details key={k} open={k === "SKILL.md"}>
              <summary>{k}</summary>
              <pre className="log">{v}</pre>
            </details>
          ))}
          <div className="row">
            <button className="primary" onClick={async () => {
              if (!confirm("לאשר כסקיל טקסטואלי פעיל? קוד לא יורץ.")) return;
              await run(api.post(`/api/skills/${review.s.id}/approve`, { version: review.ver, confirm: true }), "אושר");
              setReview(null);
              load();
            }}>אשר כסקיל טקסטואלי</button>
            <button onClick={() => setReview(null)}>סגור</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
