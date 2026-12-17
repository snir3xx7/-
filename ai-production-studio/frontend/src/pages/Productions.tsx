import React, { useState } from "react";
import { api, dataUrl } from "../api";
import { run, usePoll } from "../ui";
import { setCurrentPid } from "./Home";
import AgentTimeline, { ProgressHead } from "../AgentTimeline";
import StudioRoom from "../StudioRoom";

// "My productions": every automatic run as one card — where it is, how long is left, and one button to cancel.

export const dur = (s: number) => {
  s = Math.max(0, Math.round(s));
  if (s < 60) return "פחות מדקה";
  const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
  return h ? `${h} ש׳${m ? ` ו־${m} דק׳` : ""}` : `${m} דק׳`;
};
const clock = (ts: number) => new Date(ts * 1000).toLocaleTimeString("he-IL", { hour: "2-digit", minute: "2-digit" });

// "no chat/vision model connected" is said once above the list, not inside every card
const realReview = (t?: string | null) => !!t && !/^אין מודל/.test(t);
const noModel = (p: any) => (!!p.plan_review && !realReview(p.plan_review)) || (!!p.film?.review && !realReview(p.film.review));
const day = (ts?: number) => ts ? new Date(ts * 1000).toLocaleDateString("he-IL", { day: "numeric", month: "short" }) : "";
const len = (s?: number) => s ? (s >= 60 ? `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}` : `${Math.round(s)} ש׳`) : "";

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

export function ProductionCard({ p, onChange, onClose }: { p: any; onChange: () => void; onClose?: () => void }) {
  const [label, kind] = state(p);
  const [tl, setTl] = useState<"" | "room" | "tl">("");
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
  const hide = async (archived: boolean) => {
    const r = await run(api.post(`/api/projects/${p.id}/archive`, { archived }),
      archived ? "הוסתר מהרשימה (שום דבר לא נמחק)" : "חזר לרשימה");
    if (r) { onClose?.(); onChange(); }
  };
  return (
    <div className={`prod-card k-${kind}`}>
      <div className="row">
        <b className="grow">{p.name}</b>
        <span className="muted small-t">{day(p.updated)}</span>
        <span className={`pill k-${kind}`}>{label}</span>
        {onClose && <button className="small ghost" onClick={onClose} title="סגור">✕</button>}
      </div>
      {idea && idea !== p.name && <div className="muted idea">{idea}</div>}
      {!p.delivered && !p.cancelled && (
        <>
          {p.progress && p.progress.state !== "none" ? (
            <ProgressHead p={p.progress} compact />
          ) : (
            <div className="bar" title={`${p.percent}%`}>
              <i style={{ width: `${Math.max(3, p.percent)}%` }} />
            </div>
          )}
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
          {p.active && p.eta?.sec > 0 && !p.progress && (
            <div className="eta">
              ⏱️ נשאר בערך <b>{dur(p.eta.sec)}</b> · סיום משוער <b>{clock(p.eta.finish)}</b>
              {!p.eta.measured && <span className="muted"> (הערכה ראשונית — תתדייק אחרי השוט הראשון)</span>}
            </div>
          )}
          {p.sketch_wait && (
            <div className="sketch-wait">
              🧊 הסקיצה האפורה מוכנה. צפה בה, תקן אם צריך ואשר כדי להתחיל לרנדר.
              <button className="primary" onClick={() => (location.hash = `#/p/${p.id}/blockout`)}>פתח סקיצה לאישור</button>
            </div>
          )}
          {p.halted && <div className="blocker">⚠️ {p.halted}</div>}
        </>
      )}
      {(p.active || p.delivered || p.halted) && (
        <>
          <span className="row" style={{ gap: 4 }}>
            <button className="small ghost atl-toggle" onClick={() => setTl(tl === "room" ? "" : "room")} aria-expanded={tl === "room"}>
              {tl === "room" ? "▾ הסתר אולפן" : "🏢 האולפן"}
            </button>
            <button className="small ghost atl-toggle" onClick={() => setTl(tl === "tl" ? "" : "tl")} aria-expanded={tl === "tl"}>
              {tl === "tl" ? "▾ הסתר ציר זמן" : "🧭 ציר זמן של הסוכנים"}
            </button>
          </span>
          {tl === "room" && <StudioRoom pid={p.id} compact noHead={!p.delivered && !p.cancelled && !!p.progress} />}
          {tl === "tl" && <AgentTimeline pid={p.id} compact noHead={!p.delivered && !p.cancelled && !!p.progress} />}
        </>
      )}
      {p.understood?.shots?.length > 0 && (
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
      {realReview(p.plan_review) && <div className="review">🧐 בקרת תוכנית מול הבקשה: {p.plan_review}</div>}
      {p.draft && p.delivered && <DraftPicker p={p} onChange={onChange} />}
      {p.film && p.delivered && (
        <div className="film">
          <video src={dataUrl(p.film.path)} poster={dataUrl(p.film.poster)} controls />
          {realReview(p.film.review) && <div className="review">🧐 בקרת הסרט המוגמר: {p.film.review}</div>}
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
        {!p.active && (p.archived
          ? <button className="small ghost" onClick={() => hide(false)}>↩ החזר לרשימה</button>
          : <button className="small ghost" onClick={() => hide(true)} title="מסתיר מהרשימה. הקבצים נשארים">🗂 הסתר</button>)}
        <a href={`#/p/${p.id}/production`} onClick={() => setCurrentPid(p.id)}>
          פרטים מלאים
        </a>
      </div>
    </div>
  );
}

function Tile({ p, onOpen }: { p: any; onOpen: () => void }) {
  const [label, kind] = state(p);
  return (
    <button className={`prod-tile k-${kind}`} onClick={onOpen} title={p.idea || p.name}>
      <span className="pic">
        {p.film?.poster ? <img src={dataUrl(p.film.poster)} alt="" loading="lazy" /> : <span className="ph">🎬</span>}
        <span className={`pill k-${kind}`}>{label}</span>
        {p.film?.duration ? <span className="len">{len(p.film.duration)}</span> : null}
      </span>
      <b>{p.name}</b>
      <span className="muted small-t">{day(p.updated)}{p.draft ? " · ⚡ טיוטה" : ""}{p.shots ? ` · ${p.shots} שוטים` : ""}</span>
    </button>
  );
}

const FRESH = 3600; // the newest production stays open on the home screen for an hour

// "in production now": a small strip at the top of the create screen for every running production
export function NowRunning() {
  const [list] = usePoll<any[]>(() => api.get("/api/productions"), 5000);
  const live = (list || []).filter((p) => p.active && p.progress && p.progress.state !== "none");
  if (!live.length) return null;
  return (
    <div className="now-running" aria-label="בהפקה עכשיו">
      {live.map((p) => (
        <div key={p.id} className="now-card">
          <div className="row">
            <b>🎬 בהפקה עכשיו: {p.name}</b>
            <span className="spacer" />
            <a href={`#/p/${p.id}/production`}><button className="small">ציר זמן ופרטים</button></a>
          </div>
          <ProgressHead p={p.progress} compact />
        </div>
      ))}
    </div>
  );
}

export function ProductionsList({ limit, compact, query = "", sort = "new", archived = false }:
  { limit?: number; compact?: boolean; query?: string; sort?: string; archived?: boolean }) {
  const [list, reload] = usePoll<any[]>(() => api.get(`/api/productions${archived ? "?archived=1" : ""}`), 5000);
  const [open, setOpen] = useState<string | null>(null);
  if (!list) return <div className="muted">טוען…</div>;
  const q = query.trim();
  const found = q ? list.filter((p) => `${p.name} ${p.idea}`.includes(q)) : list;
  const live = archived ? [] : found.filter((p) => p.active || (p.halted && !p.cancelled));
  let rest = found.filter((p) => !live.includes(p));
  rest = [...rest].sort((a, b) => sort === "old" ? (a.updated || 0) - (b.updated || 0)
    : sort === "name" ? String(a.name).localeCompare(String(b.name), "he") : (b.updated || 0) - (a.updated || 0));
  const newest = rest[0];
  const fresh = compact && !q && newest && Date.now() / 1000 - (newest.updated || 0) < FRESH ? newest : null;
  let tiles = rest.filter((p) => p !== fresh);
  if (limit) tiles = tiles.slice(0, limit);
  const opened = rest.find((p) => p.id === open && p !== fresh);
  if (!live.length && !rest.length)
    return compact ? null : (
      <div className="empty">
        {q ? "לא נמצאו הפקות שמתאימות לחיפוש." : archived ? "אין הפקות מוסתרות." :
          "עוד אין הפקות. כתוב רעיון במסך ״יצירה״ ולחץ ״תפיק״."}
      </div>
    );
  return (
    <div className="prod-list">
      {found.some(noModel) && (
        <div className="muted small-t notice">💡 חלק מהבדיקות האוטומטיות לא בוצעו כי לא היה מחובר מודל שיחה או ראייה. אפשר לחבר במסך ״הגדרות״.</div>
      )}
      {live.map((p) => <ProductionCard key={p.id} p={p} onChange={reload} />)}
      {fresh && <ProductionCard key={fresh.id} p={fresh} onChange={reload} />}
      {opened && <ProductionCard key={"o" + opened.id} p={opened} onChange={reload} onClose={() => setOpen(null)} />}
      {tiles.length > 0 && (
        <div className="prod-grid">
          {tiles.map((p) => <Tile key={p.id} p={p} onOpen={() => { setOpen(open === p.id ? null : p.id); window.scrollTo({ top: 0, behavior: "smooth" }); }} />)}
        </div>
      )}
      {compact && limit && rest.length - (fresh ? 1 : 0) > limit && (
        <a className="more" href="#/my">כל ההפקות ({rest.length}) ←</a>
      )}
    </div>
  );
}

export default function ProductionsPage() {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("new");
  const [archived, setArchived] = useState(false);
  return (
    <div className="hero">
      <div className="hero-title">
        <h1>📂 ההפקות שלי</h1>
        <p>מה רץ עכשיו, כמה זמן נשאר, ומה מוכן לצפייה. לוחצים על הפקה כדי לפתוח אותה.</p>
      </div>
      <div className="row prod-tools">
        <input className="grow" placeholder="🔍 חיפוש לפי שם או רעיון" value={query} onChange={(e) => setQuery(e.target.value)} />
        <select aria-label="מיון" value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="new">החדשות קודם</option>
          <option value="old">הישנות קודם</option>
          <option value="name">לפי שם</option>
        </select>
        <label><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> מוסתרות</label>
      </div>
      <ProductionsList key={archived ? "a" : "l"} query={query} sort={sort} archived={archived} />
    </div>
  );
}
