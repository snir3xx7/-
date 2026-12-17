import React, { useState } from "react";
import { api, dataUrl, fmt, verdictHe, when } from "../api";
import { ProduceDialog } from "../Chat";
import type { TabProps } from "../pages/Project";
import { Badge, Empty, run, usePoll } from "../ui";
import AgentTimeline from "../AgentTimeline";
import StudioRoom from "../StudioRoom";

// the agents at work: the virtual studio (a room with a station per agent) or the time line, the same data
function AgentViews({ pid }: { pid: string }) {
  const [view, setView] = React.useState<string>(() => localStorage.getItem("studio.agents.view") || "room");
  const pick = (v: string) => { localStorage.setItem("studio.agents.view", v); setView(v); };
  return (
    <div className="panel">
      <div className="row" style={{ alignItems: "center" }}>
        <h3 style={{ margin: 0 }}>{view === "room" ? "🏢 האולפן" : "🧭 ציר זמן של הסוכנים"}</h3>
        <span className="spacer" />
        <span className="view-switch" role="group" aria-label="תצוגה">
          <button className={`small ${view === "room" ? "primary" : ""}`} onClick={() => pick("room")}>🏢 אולפן</button>
          <button className={`small ${view === "tl" ? "primary" : ""}`} onClick={() => pick("tl")}>🧭 ציר זמן</button>
        </span>
      </div>
      {view === "room" ? <StudioRoom pid={pid} /> : <AgentTimeline pid={pid} />}
    </div>
  );
}

export function Approvals({ pid, onDone }: { pid?: string; onDone?: () => void }) {
  const [aps, reload] = usePoll(() => api.get(`/api/approvals?status=pending${pid ? `&project_id=${pid}` : ""}`), 2500, [pid]);
  if (!aps?.length) return null;
  return (
    <div className="panel" style={{ borderColor: "var(--warn)" }}>
      <h3>נדרש אישור</h3>
      {aps.map((a: any) => (
        <div key={a.id} className="col" style={{ borderBottom: "1px solid var(--line)", paddingBottom: 8 }}>
          <b>{a.title}</b>
          <div>{a.detail}</div>
          {a.payload?.preview && <video src={dataUrl(a.payload.preview)} controls style={{ maxHeight: 300 }} />}
          {a.payload?.test?.take_id && <div className="muted">טייק מבחן: {a.payload.test.take_id} · {a.payload.test.seconds} ש׳ רנדר · בקרה: {verdictHe(a.payload.test.verdict)}</div>}
          <div className="row">
            <button className="primary" onClick={async () => { await run(api.post(`/api/approvals/${a.id}/decide`, { approve: true }), "אושר"); reload(); onDone?.(); }}>{a.kind === "missing_take" ? "אשר ידנית את הטייקים האלה" : "אשר"}</button>
            <button className="danger" onClick={async () => { await run(api.post(`/api/approvals/${a.id}/decide`, { approve: false }), "נדחה"); reload(); onDone?.(); }}>{a.kind === "missing_take" ? "דחה ועצור" : "דחה"}</button>
          </div>
        </div>
      ))}
    </div>
  );
}

export function JobsTable({ jobs, reload, showProject }: { jobs: any[]; reload: () => void; showProject?: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  const act = async (id: string, a: string) => {
    await run(api.post(`/api/jobs/${id}/${a}`));
    reload();
  };
  if (!jobs.length) return <Empty>אין עבודות.</Empty>;
  return (
    <table>
      <thead>
        <tr><th>עבודה</th><th>מצב</th><th>ניסיונות</th><th>זמן</th><th>שגיאה</th><th>פעולות</th></tr>
      </thead>
      <tbody>
        {jobs.map((j) => (
          <React.Fragment key={j.id}>
            <tr>
              <td>
                {j.title} {j.heavy ? <span className="badge">כבד</span> : null}
                {j.external_id && <div className="muted mono">ext: {j.external_id}</div>}
              </td>
              <td><Badge s={j.status} /></td>
              <td>{j.attempts}/{j.max_attempts}</td>
              <td className="muted">{j.started ? `${fmt(((j.finished || Date.now() / 1000) - j.started))} ש׳` : "—"}</td>
              <td style={{ maxWidth: 300 }}>{j.error_kind && <span className="badge b-fail">{j.error_kind}</span>} {j.error?.slice(0, 160)}</td>
              <td className="row small">
                <button onClick={() => setOpen(open === j.id ? null : j.id)}>לוג</button>
                {["queued", "running", "held", "blocked"].includes(j.status) && <button onClick={() => act(j.id, "cancel")}>בטל</button>}
                {["failed", "cancelled"].includes(j.status) && <button onClick={() => act(j.id, "retry")}>נסה שוב שלב זה</button>}
                {j.status === "queued" && <button onClick={() => act(j.id, "hold")}>השהה</button>}
                {j.status === "held" && <button onClick={() => act(j.id, "release")}>שחרר</button>}
                {["queued", "held"].includes(j.status) && (
                  <>
                    <button aria-label="קדם" onClick={() => act(j.id, "up")}>▲</button>
                    <button aria-label="אחר" onClick={() => act(j.id, "down")}>▼</button>
                  </>
                )}
              </td>
            </tr>
            {open === j.id && (
              <tr>
                <td colSpan={6}>
                  <pre className="log">{j.log || "(ריק)"}</pre>
                </td>
              </tr>
            )}
          </React.Fragment>
        ))}
      </tbody>
    </table>
  );
}

export function QueueTab({ pid }: TabProps) {
  const [data, reload] = usePoll(() => api.get(`/api/jobs?project_id=${pid}`), 2000, [pid]);
  const [filter, setFilter] = useState("all");
  const jobs = (data?.jobs || []).filter((j: any) => filter === "all" || j.status === filter);
  const counts = (data?.jobs || []).reduce((m: any, j: any) => ((m[j.status] = (m[j.status] || 0) + 1), m), {});
  return (
    <div className="panel">
      <div className="row">
        <h3 className="grow">תור עבודה</h3>
        {data?.paused ? (
          <button className="primary" onClick={async () => { await run(api.post("/api/queue/resume")); reload(); }}>המשך תור</button>
        ) : (
          <button onClick={async () => { await run(api.post("/api/queue/pause")); reload(); }}>השהה תור (עבודה רצה תסתיים)</button>
        )}
        <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="סינון">
          <option value="all">הכל ({data?.jobs?.length || 0})</option>
          {Object.entries(counts).map(([k, v]: any) => <option key={k} value={k}>{k} ({v})</option>)}
        </select>
      </div>
      <p className="muted">רנדר כבד אחד בכל פעם כברירת מחדל (הגדרות). עבודות שהסתיימו לא נשלחות שוב; אחרי הפעלה מחדש התור ממשיך מהשלב האחרון. אין אחוזי התקדמות מומצאים — רק מצב ולוג.</p>
      <JobsTable jobs={jobs} reload={reload} />
    </div>
  );
}

export function ProductionTab({ pid, doc, reload }: TabProps) {
  const [dlg, setDlg] = useState(false);
  const [runs] = usePoll(() => api.get(`/api/projects/${pid}/runs`), 5000, [pid]);
  const pr = doc.production || {};
  const d = pr.delivery;
  return (
    <div className="col">
      <div className="row">
        <button className="primary" onClick={() => setDlg(true)}>🎬 הפק סרט מוגמר</button>
        {pr.active && <button className="danger" onClick={async () => { await run(api.post(`/api/projects/${pid}/produce/stop`), "ההפקה נעצרה"); reload(); }}>עצור הפקה</button>}
        {!pr.active && pr.stage && pr.stage !== "delivered" && pr.stage !== "idle" && (
          <button onClick={async () => { await run(api.post(`/api/projects/${pid}/produce/resume`), "ממשיך מהשלב האחרון"); reload(); }}>המשך מהשלב האחרון</button>
        )}
        {pr.engine_label && <span className="muted">מנוע: {pr.engine_label} — {pr.proves_he}</span>}
      </div>
      {pr.halted && <div className="blocker"><b>ההפקה נעצרה:</b> {pr.halted}</div>}
      <Approvals pid={pid} onDone={reload} />
      {pr.steps && (
        <AgentViews pid={pid} />
      )}
      {pr.steps ? (
        <div className="steps">
          {pr.steps.map((s: any) => (
            <div key={s.key} className={`step ${s.status}`} title={s.detail}>
              {s.status === "done" ? "✓ " : s.status === "failed" ? "✗ " : s.status === "waiting" ? "⏸ " : s.status === "active" ? "▶ " : ""}
              {s.label}
              {s.detail && s.status !== "done" && <div className="muted" style={{ fontSize: 11 }}>{s.detail}</div>}
            </div>
          ))}
        </div>
      ) : (
        <Empty>ההפקה עוד לא התחילה. לחץ ״הפק סרט מוגמר״.</Empty>
      )}
      {pr.test && (
        <div className="panel">
          <h3>טייק מבחן</h3>
          <div>זמן רנדר: {pr.test.seconds} ש׳ · גודל: {(pr.test.bytes / 1e6).toFixed(1)}MB · בקרה: {verdictHe(pr.test.verdict)}</div>
        </div>
      )}
      {d && (
        <div className="panel">
          <div className="row">
            <h3 className="grow">{d.label_he}</h3>
            <Badge s={d.verification.status} kind={d.verification.status} />
          </div>
          <Delivery pid={pid} e={d} />
        </div>
      )}
      <div className="panel">
        <h3>מי עשה מה — ריצות המפיק</h3>
        {(runs || []).length === 0 && <div className="muted">אין ריצות.</div>}
        {(runs || []).slice(0, 5).map((r: any) => (
          <details key={r.id}>
            <summary>
              {when(r.created)} · {r.kind} · <Badge s={r.status === "done" ? "succeeded" : r.status === "failed" ? "failed" : "running"} /> {r.request?.slice(0, 80)}
            </summary>
            <table>
              <tbody>
                {r.tasks.map((t: any) => (
                  <tr key={t.id}>
                    <td>{t.agent_id}</td>
                    <td>{t.title}</td>
                    <td><Badge s={t.status === "done" ? "succeeded" : t.status} /></td>
                    <td>{t.source === "template" ? <span className="badge b-template">תבנית — ללא מודל</span> : t.source === "llm" ? <span className="badge b-active">מודל מקומי</span> : ""}</td>
                    <td className="muted">{t.output?.he || t.error || ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="muted">העברות: {r.handoffs.map((h: any) => `${h.from_agent}→${h.to_agent} (v${h.doc_version}, ${h.files.length} קבצים)`).join(" · ")}</div>
          </details>
        ))}
      </div>
      {dlg && <ProduceDialog pid={pid} onClose={() => { setDlg(false); reload(); }} />}
    </div>
  );
}

export function Delivery({ pid, e }: { pid: string; e: any }) {
  return (
    <div className="grid2">
      <div>
        <video src={dataUrl(e.path)} poster={dataUrl(e.poster)} controls style={{ width: "100%" }} />
        <div className="row" style={{ marginTop: 6 }}>
          <a href={dataUrl(e.path)} target="_blank" rel="noreferrer"><button>נגן</button></a>
          <a href={dataUrl(e.path)} download><button>הורד MP4</button></a>
          <button onClick={async () => {
            if (!confirm("לפתוח את הקובץ ב־Finder? (פעולת מערכת מוגדרת)")) return;
            const r: any = await run(api.post("/api/bridge", { action: "reveal", project_id: pid, path: e.path, confirm: true }));
            if (r && !r.ok) alert(r.error + "\n" + r.path);
          }}>פתח ב־Finder</button>
          <a href={`#/p/${pid}/edit`}><button>ייצא גרסה נוספת</button></a>
        </div>
        {e.poster && <div className="muted">תמונת שער: <a href={dataUrl(e.poster)} target="_blank" rel="noreferrer">פתח</a></div>}
      </div>
      <table>
        <tbody>
          {e.verification.checks.map((c: any, i: number) => (
            <tr key={i}>
              <td>{c.name}</td>
              <td><Badge s={c.status} kind={c.status} /></td>
              <td>{c.detail}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ExportTab({ pid, doc }: TabProps) {
  const ex = (k: string, l: string, note = "") => (
    <div className="row">
      <a href={`/api/projects/${pid}/export/${k}`} target={k.endsWith(".html") ? "_blank" : undefined} rel="noreferrer">
        <button>{l}</button>
      </a>
      <span className="muted">{note}</span>
    </div>
  );
  return (
    <div className="col">
      <div className="panel">
        <h3>מסמכים</h3>
        {ex("storyboard.html", "לוח שוטים להדפסה (HTML → PDF)", "נפתח בלשונית; ״הדפס / שמור כ־PDF״")}
        {ex("shots.csv", "רשימת שוטים CSV")}
        {ex("shots.json", "רשימת שוטים JSON")}
        {ex("prompts.md", "פרומפטים Markdown")}
        {ex("timeline.json", "מבנה עריכה JSON", "לקריאה חוזרת באולפן")}
        {ex("premiere.zip", "Adobe Premiere Pro (XML)", "רצף מוכן ל־Premiere: כל השוטים עם נקודות החיתוך, המעברים, השיר, וסמנים לכותרות ולכיתובים (+ קובץ srt). הקבצים נשארים מקושרים במקומם. נפתח ב־File ← Import. לא עוברים: תיקון חשיפה וכותרת צרובה.")}
        {ex("edit.edl", "EDL (חיתוכים בלבד)", "נשמרים: סדר, נקודות כניסה/יציאה, דיזולבים. לא נשמרים: אודיו, תיקוני חשיפה, טקסט, פיידים — אלה מופיעים רק בווידאו המרונדר.")}
        {ex("backup.zip", "גיבוי פרויקט מלא (ZIP)", "כל הקבצים + project.json")}
      </div>
      <div className="panel">
        <div className="row">
          <h3 className="grow">אנימטיק</h3>
          <button onClick={async () => { await run(api.post(`/api/projects/${pid}/animatic`, { use_clips: false }), "אנימטיק מסטילס בתור"); }}>הרכב אנימטיק מסטילס</button>
          <button onClick={async () => { await run(api.post(`/api/projects/${pid}/animatic`, { use_clips: true }), "אנימטיק עם קליפים בתור"); }}>החלף סטילס בקליפים שנבחרו</button>
        </div>
        <p className="muted">אנימטיק מסומן בבירור (ANIMATIC על התמונה) ואינו מוצג כווידאו שנוצר במודל.</p>
      </div>
      <div className="panel">
        <h3>קבצים שיוצאו</h3>
        {(doc.exports || []).length === 0 && <div className="muted">עוד אין.</div>}
        {(doc.exports || []).slice().reverse().map((e: any) => (
          <div key={e.id} className="panel" style={{ marginBottom: 8 }}>
            <div className="row">
              <b>{e.label_he || e.kind}</b>
              <span className="muted">{when(e.created)} · {e.aspect || ""}</span>
              {e.verification && <Badge s={e.verification.status} kind={e.verification.status} />}
            </div>
            {e.verification ? <Delivery pid={pid} e={e} /> : <video src={dataUrl(e.path)} controls style={{ maxHeight: 280 }} />}
          </div>
        ))}
      </div>
    </div>
  );
}
