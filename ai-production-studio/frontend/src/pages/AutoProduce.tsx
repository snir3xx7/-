import React, { useEffect, useRef, useState } from "react";
import { api, dataUrl } from "../api";
import { run, toast } from "../ui";
import { Delivery } from "../tabs/Production";
import { setCurrentPid } from "./Home";

// One box → finished film. The idea goes to the producer as the same "produce from scratch" command the chat
// understands, so the run follows the studio's own rules (standing approval, limits, QC) — nothing is bypassed.

const DURATIONS = [5, 10, 15, 20, 30, 60];
const ASPECTS: [string, string][] = [
  ["16:9", "16:9 — מסך רחב"],
  ["9:16", "9:16 — רילס / טיקטוק"],
  ["1:1", "1:1 — ריבוע"],
  ["4:5", "4:5 — פיד"],
];
const ICON: Record<string, string> = { done: "✅", active: "⏳", waiting: "⏸️", failed: "❌", pending: "○" };
const AUTO_PID = "auto_pid";

const elapsed = (from?: number) => {
  if (!from) return "";
  const s = Math.max(0, Math.round(Date.now() / 1000 - from));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `${h} ש׳ ${m} דק׳` : `${m} דק׳`;
};

export default function AutoProduce({ projects, onChanged }: { projects: any[]; onChanged: () => void }) {
  const [idea, setIdea] = useState("");
  const [dur, setDur] = useState(5);
  const [aspect, setAspect] = useState("16:9");
  const [target, setTarget] = useState("new");
  const [pid, setPid] = useState(localStorage.getItem(AUTO_PID) || "");
  const [doc, setDoc] = useState<any>(null);
  const [jobs, setJobs] = useState<any[]>([]);
  const [sending, setSending] = useState(false);
  const [planning, setPlanning] = useState(false);
  const [reply, setReply] = useState("");
  const alive = useRef(true);

  const poll = async (p = pid) => {
    if (!p) return;
    try {
      const [d, j] = await Promise.all([api.get(`/api/projects/${p}`), api.get(`/api/jobs?project_id=${p}`)]);
      if (!alive.current) return;
      setDoc(d);
      setJobs(j.jobs || []);
      if (d.production?.active) setPlanning(false);
    } catch {
      /* project gone or server restarting: keep the last picture */
    }
  };
  useEffect(() => {
    alive.current = true;
    poll();
    const t = setInterval(() => poll(), 4000);
    return () => {
      alive.current = false;
      clearInterval(t);
    };
  }, [pid]);

  const busy = sending || planning || !!doc?.production?.active;

  const start = async () => {
    const text = idea.trim();
    if (!text) return;
    setSending(true);
    setReply("");
    try {
      const st = await api.get("/api/settings");
      if (!st.video_engine) {
        // the user asked for full automation: "ask me" would stop the run at the first step
        await api.patch("/api/settings", { video_engine: "auto" });
        window.dispatchEvent(new Event("studio:settings"));
        toast("מנוע היצירה הוגדר ל״אוטומטי — מה שמחובר״");
      }
      let p = target;
      if (target === "new") {
        const made = await run(api.post("/api/projects", { name: text.slice(0, 48) }));
        if (!made) return;
        p = made.id;
      }
      setPid(p);
      localStorage.setItem(AUTO_PID, p);
      setCurrentPid(p);
      setDoc(null);
      onChanged();
      setPlanning(true);
      setSending(false);
      // planning runs inside this request and can take a while; the progress below is polled separately
      api
        .post(`/api/projects/${p}/chat`, { text: `תפיק לי מאפס קליפ של ${dur} שניות ב־${aspect} על ${text}` })
        .then((r: any) => {
          if (r?.text) setReply(String(r.text));
          poll(p);
          onChanged();
        })
        .catch((e) => setReply("המפיק לא ענה בזמן — ההפקה ממשיכה לרוץ ברקע אם התחילה. " + (e?.message || "")))
        .finally(() => setPlanning(false));
    } finally {
      setSending(false);
    }
  };

  const prod = doc?.production || {};
  const steps: any[] = (prod.steps || []).filter((s: any) => !(doc?.approval_mode === "auto" && ["concept", "takes_review", "roughcut"].includes(s.key) && s.status === "pending"));
  const running = jobs.filter((j) => j.status === "running");
  const queued = jobs.filter((j) => j.status === "queued").length;
  const film = [...(doc?.exports || [])].reverse().find((e: any) => e.kind === "film");
  const shots = doc?.shots || [];
  const withTake = shots.filter((s: any) => s.selected_take).length;

  return (
    <div className="hero">
      <div className="hero-title">
        <h1>🎬 הפקה אוטומטית</h1>
        <p>כותבים מה רוצים לראות — האולפן מתכנן, מצלם, בודק איכות, עורך ומוסר קובץ MP4. בלי לעצור לשאול.</p>
      </div>
      <div className="hero-card">
        <textarea
          aria-label="מה להפיק"
          className="hero-input"
          placeholder="למשל: ספל קפה חם על שולחן עץ ליד חלון, אור בוקר, אדים עולים לאט, וילון זז ברוח, מצלמה מתקרבת לאט, ריאליסטי"
          value={idea}
          onChange={(e) => setIdea(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && !busy) start();
          }}
          disabled={busy}
        />
        <div className="hero-opts">
          <label>
            אורך
            <select value={dur} onChange={(e) => setDur(Number(e.target.value))} disabled={busy}>
              {DURATIONS.map((d) => (
                <option key={d} value={d}>{d} שניות</option>
              ))}
            </select>
          </label>
          <label>
            פורמט
            <select value={aspect} onChange={(e) => setAspect(e.target.value)} disabled={busy}>
              {ASPECTS.map(([v, l]) => (
                <option key={v} value={v}>{l}</option>
              ))}
            </select>
          </label>
          <label>
            לאן
            <select value={target} onChange={(e) => setTarget(e.target.value)} disabled={busy}>
              <option value="new">פרויקט חדש</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
          </label>
        </div>
        <button className="go" onClick={start} disabled={busy || !idea.trim()}>
          {sending ? "שולח…" : busy ? "הפקה רצה…" : "🎬 תפיק — מההתחלה ועד קובץ מוגמר"}
        </button>
      </div>

      {pid && doc && (
        <div className="hero-card live">
          <div className="row">
            <b>{doc.name}</b>
            <span className="spacer" />
            {prod.started && <span className="muted">רץ {elapsed(prod.started)}</span>}
            <a href={`#/p/${pid}/production`} onClick={() => setCurrentPid(pid)}>פרטים מלאים</a>
          </div>
          {planning && !prod.active && (
            <div className="status-line">
              <span className="spinner" /> המפיק מתכנן את השוטים, התסריט והלוק… (במודל מקומי זה יכול לקחת כמה דקות)
            </div>
          )}
          {steps.length > 0 && (
            <ol className="auto-steps">
              {steps.map((s: any) => (
                <li key={s.key} className={`st-${s.status}`}>
                  <span className="ic">{s.status === "active" ? <span className="spinner" /> : ICON[s.status] || "○"}</span>
                  <span className="lb">{s.label}</span>
                  {s.detail && <span className="dt">{s.detail}</span>}
                </li>
              ))}
            </ol>
          )}
          {shots.length > 0 && prod.stage && !["plan", "look"].includes(prod.stage) && (
            <>
              <div className="bar" title={`${withTake} מתוך ${shots.length} שוטים עם טייק`}>
                <i style={{ width: `${Math.round((withTake / shots.length) * 100)}%` }} />
              </div>
              <div className="muted" style={{ fontSize: 12 }}>שוטים מוכנים: {withTake} מתוך {shots.length}</div>
            </>
          )}
          {running.map((j) => (
            <div key={j.id} className="status-line">
              <span className="spinner" /> עכשיו: {j.title} · {elapsed(j.started)}
              {queued > 0 && <span className="muted"> · עוד {queued} בתור</span>}
            </div>
          ))}
          {prod.halted && (
            <div className="blocker">
              <b>ההפקה נעצרה:</b> {prod.halted}
              <div className="row" style={{ marginTop: 6 }}>
                <button className="primary" onClick={() => run(api.post(`/api/projects/${pid}/produce/resume`), "ממשיך").then(() => poll())}>
                  המשך מהשלב האחרון
                </button>
              </div>
            </div>
          )}
          {prod.active && (
            <button className="small danger" onClick={() => confirm("לעצור את ההפקה? אפשר להמשיך אחר כך מאותו שלב.") && run(api.post(`/api/projects/${pid}/produce/stop`), "נעצר").then(() => poll())}>
              עצור הפקה
            </button>
          )}
          {reply && !prod.active && !film && <div className="reply">{reply}</div>}
          {film && prod.stage === "delivered" && (
            <div className="done">
              <h3>✅ הסרט מוכן</h3>
              {film.verification ? <Delivery pid={pid} e={film} /> : <video src={dataUrl(film.path)} controls style={{ width: "100%" }} />}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
