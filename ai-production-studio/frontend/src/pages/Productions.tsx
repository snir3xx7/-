import React, { useState } from "react";
import { api, dataUrl } from "../api";
import { run, usePoll } from "../ui";
import { setCurrentPid } from "./Home";

// "My productions": every automatic run as one card — where it is, how long is left, and one button to cancel.

export const dur = (s: number) => {
  s = Math.max(0, Math.round(s));
  if (s < 60) return "פחות מדקה";
  const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
  return h ? `${h} ש׳${m ? ` ו־${m} דק׳` : ""}` : `${m} דק׳`;
};
const clock = (ts: number) => new Date(ts * 1000).toLocaleTimeString("he-IL", { hour: "2-digit", minute: "2-digit" });

function state(p: any): [string, string] {
  if (p.delivered) return ["מוכן", "ok"];
  if (p.cancelled) return ["בוטל", "off"];
  if (p.halted) return ["נעצר", "warn"];
  if (p.active) return ["רץ עכשיו", "run"];
  return ["לא פעיל", "off"];
}

function DraftPicker({ p, onChange }: { p: any; onChange: () => void }) {
  const d = p.draft;
  const [sel, setSel] = useState<Record<string, boolean>>({});
  const ids = Object.keys(sel).filter((k) => sel[k]);
  const reps = d.shots.filter((s: any) => sel[s.id]).reduce((n: number, s: any) => n + s.repeats, 0);
  const go = async () => {
    if (!ids.length) return;
    if (!confirm(`לשדרג ${ids.length} שוטים ל${d.quality_label}?\nזמן משוער: ${dur(ids.length * d.per_shot_sec)}. השוטים האחרים נשארים מהטיוטה.`)) return;
    const r = await run(api.post(`/api/projects/${p.id}/produce/upgrade`, { shot_ids: ids }), "השדרוג התחיל");
    if (r) onChange();
  };
  return (
    <div className="draft">
      <div className="row">
        <b>⚡ {d.upgraded ? "אפשר לשדרג עוד שוטים" : "הטיוטה מוכנה"} — סמן את השוטים שאהבת, והם ייוצרו באיכות גבוהה</b>
        <span className="spacer" />
        <button className="small ghost" onClick={() => setSel(Object.fromEntries(d.shots.map((s: any) => [s.id, true])))}>סמן הכול</button>
        <button className="small ghost" onClick={() => setSel({})}>נקה</button>
      </div>
      <div className="draft-grid">
        {d.shots.map((s: any) => (
          <label key={s.id} className={`draft-shot ${sel[s.id] ? "on" : ""}`} title={s.action}>
            {s.thumb ? <img src={dataUrl(s.thumb)} alt="" loading="lazy" /> :
              s.video ? <video src={dataUrl(s.video)} preload="metadata" muted /> : <div className="ph" />}
            <span className="cap">
              <input type="checkbox" checked={!!sel[s.id]} onChange={(e) => setSel({ ...sel, [s.id]: e.target.checked })} />
              {" "}{s.n}{s.upgraded ? " ✓ שודרג" : ""}{s.repeats ? ` · חוזר ×${s.repeats + 1}` : ""}
            </span>
            {s.lyric && <span className="lyr">♪ {s.lyric}</span>}
          </label>
        ))}
      </div>
      <div className="row">
        <button className="primary" disabled={!ids.length} onClick={go}>
          ⬆️ שדרג {ids.length || ""} שוטים ל{d.quality_label}
        </button>
        {ids.length > 0 && (
          <span className="muted">
            זמן משוער: {dur(ids.length * d.per_shot_sec)}{reps ? ` · כולל ${reps} חזרות בפזמון בלי זמן נוסף` : ""}
          </span>
        )}
      </div>
    </div>
  );
}

export function ProductionCard({ p, onChange }: { p: any; onChange: () => void }) {
  const [label, kind] = state(p);
  // the brief keeps the whole command ("קליפ של 10 שניות ב־16:9 על …"); the card shows just the idea
  const idea = String(p.idea || "").replace(/^קליפ (של [\d.]+ שניות|באורך השיר) ב־\S+( על )?/, "").replace(/ מהחומר שהעליתי$/, "");
  const cancel = async () => {
    if (!confirm(`לבטל את ההפקה ״${p.name}״?\nהרינדור שרץ עכשיו ייעצר. הקבצים שכבר נוצרו נשארים בפרויקט.`)) return;
    await run(api.post(`/api/projects/${p.id}/produce/cancel`), "ההפקה בוטלה");
    onChange();
  };
  const resume = async () => {
    await run(api.post(`/api/projects/${p.id}/produce/resume`), "ממשיך מהשלב האחרון");
    onChange();
  };
  return (
    <div className={`prod-card k-${kind}`}>
      <div className="row">
        <b className="grow">{p.name}</b>
        <span className={`pill k-${kind}`}>{label}</span>
      </div>
      {idea && idea !== p.name && <div className="muted idea">{idea}</div>}
      {!p.delivered && (
        <>
          <div className="bar" title={`${p.percent}%`}>
            <i style={{ width: `${Math.max(3, p.percent)}%` }} />
          </div>
          <div className="now">
            {p.active && <span className="spinner" />}
            <span>
              <b>{p.step_label || "מתחיל…"}</b>
              {p.step_detail ? ` — ${p.step_detail}` : ""}
            </span>
          </div>
          {p.shots > 0 && <div className="muted small-t">שוטים מוכנים: {p.shots_done} מתוך {p.shots}</div>}
          {p.running.map((j: any) => (
            <div key={j.id} className="muted small-t">
              עכשיו: {j.title}
              {j.started ? ` · רץ ${dur(Date.now() / 1000 - j.started)}` : ""}
              {p.queued ? ` · עוד ${p.queued} בתור` : ""}
            </div>
          ))}
          {p.active && p.eta?.sec > 0 && (
            <div className="eta">
              ⏱️ נשאר בערך <b>{dur(p.eta.sec)}</b> · סיום משוער <b>{clock(p.eta.finish)}</b>
              {!p.eta.measured && <span className="muted"> (הערכה ראשונית — תתדייק אחרי השוט הראשון)</span>}
            </div>
          )}
          {p.halted && <div className="blocker">⚠️ {p.halted}</div>}
        </>
      )}
      {p.understood && (
        <details className="review">
          <summary>📝 איך הבנתי את הבקשה ({p.understood.shots.length} שוטים)</summary>
          {p.understood.logline && <p><b>בקצרה:</b> {p.understood.logline}</p>}
          {p.understood.tone && <p><b>אווירה:</b> {p.understood.tone}</p>}
          <ol>
            {p.understood.shots.map((s: any) => (
              <li key={s.n}>
                {s.action}
                <span className="muted"> · {s.dur ? `${Math.round(s.dur * 10) / 10} ש׳` : ""}{s.frame ? ` · ${s.frame}` : ""}{s.move ? ` · ${s.move}` : ""}</span>
              </li>
            ))}
          </ol>
        </details>
      )}
      {p.reference && (
        <details className="review">
          <summary>🎞️ מה לקחתי מסרטון ההשראה ({p.reference.keep.length})</summary>
          <ul>
            {p.reference.keep.map((k: string, i: number) => <li key={i}>✓ {k}</li>)}
            {p.reference.change.map((k: string, i: number) => <li key={"c" + i}>↻ {k}</li>)}
          </ul>
        </details>
      )}
      {p.delivered && p.notes?.length > 0 && (
        <details className="review">
          <summary>📝 מה עשיתי בדרך ({p.notes.length})</summary>
          <ul>
            {p.notes.map((n: string, i: number) => <li key={i}>{n}</li>)}
          </ul>
        </details>
      )}
      {p.plan_review && <div className="review">🧐 בקרת תוכנית מול הבקשה: {p.plan_review}</div>}
      {p.draft && p.delivered && <DraftPicker p={p} onChange={onChange} />}
      {p.film && p.delivered && (
        <div className="film">
          <video src={dataUrl(p.film.path)} poster={dataUrl(p.film.poster)} controls />
          {p.film.review && <div className="review">🧐 בקרת הסרט המוגמר: {p.film.review}</div>}
        </div>
      )}
      <div className="row acts">
        {p.active && (
          <button className="danger" onClick={cancel}>
            ⏹ בטל הפקה
          </button>
        )}
        {p.halted && !p.cancelled && (
          <>
            <button className="primary" onClick={resume}>▶️ המשך מאיפה שנעצר</button>
            <button className="danger" onClick={cancel}>⏹ בטל</button>
          </>
        )}
        {p.film && p.delivered && (
          <a href={dataUrl(p.film.path)} download>
            <button className="primary">⬇️ הורד MP4</button>
          </a>
        )}
        <span className="spacer" />
        <a href={`#/p/${p.id}/production`} onClick={() => setCurrentPid(p.id)}>
          פרטים מלאים
        </a>
      </div>
    </div>
  );
}

export function ProductionsList({ limit, compact }: { limit?: number; compact?: boolean }) {
  const [list, reload] = usePoll<any[]>(() => api.get("/api/productions"), 5000);
  if (!list) return <div className="muted">טוען…</div>;
  const shown = limit ? list.filter((p, i) => p.active || i < limit) : list;
  if (!shown.length)
    return compact ? null : <div className="empty">עוד אין הפקות. כתוב רעיון במסך ״יצירה״ ולחץ ״תפיק״.</div>;
  return (
    <div className="prod-list">
      {shown.map((p) => (
        <ProductionCard key={p.id} p={p} onChange={reload} />
      ))}
    </div>
  );
}

export default function ProductionsPage() {
  return (
    <div className="hero">
      <div className="hero-title">
        <h1>📂 ההפקות שלי</h1>
        <p>כל ההפקות: מה רץ עכשיו, כמה זמן נשאר, ומה מוכן לצפייה.</p>
      </div>
      <ProductionsList />
    </div>
  );
}
