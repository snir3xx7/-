import React, { useState } from "react";
import { api } from "./api";
import { usePoll } from "./ui";

// One production on one time line: how far it is (percent by time, until the film is ready) and a lane per
// agent showing what each one did and is doing now. Time runs right→left, like the Hebrew text around it.

export const dur = (s?: number | null) => {
  if (s == null) return "";
  s = Math.max(0, Math.round(s));
  if (s < 60) return `${s} שנ׳`;
  const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
  return h ? `${h} ש׳${m ? ` ו־${m} דק׳` : ""}` : `${m} דק׳`;
};
const clock = (ts?: number | null) =>
  ts ? new Date(ts * 1000).toLocaleTimeString("he-IL", { hour: "2-digit", minute: "2-digit" }) : "";
const ST: Record<string, string> = { waiting: "ממתין", done: "הסתיים", running: "עובד עכשיו", failed: "נכשל", cancelled: "בוטל", queued: "בתור" };

export function ProgressHead({ p, compact }: { p: any; compact?: boolean }) {
  if (!p || p.state === "none") return null;
  const pct = p.percent ?? 0;
  return (
    <div className={`prog ${p.state} ${compact ? "compact" : ""}`}>
      <div className="prog-top">
        <span className="prog-pct" aria-label={`התקדמות ${pct} אחוז`}>{p.state === "stopped" ? "—" : `${pct}%`}</span>
        <span className="prog-text">
          {p.state === "done" && <>✅ <b>הסרט מוכן</b> · לקח {dur(p.elapsed)}{p.waited > 60 ? ` (מתוכם ${dur(p.waited)} חיכה לאישור שלך)` : ""}</>}
          {p.state === "running" && (
            <>
              <b>{p.stage_label}</b>{p.stage_detail ? ` — ${p.stage_detail}` : ""}
              <br />
              <span className="muted">
                {p.turn_wait && <>⏳ {p.turn_wait.title} (כבר {dur(Date.now() / 1000 - p.turn_wait.since)}) · </>}
                עבד {dur(p.worked)} · נשאר בערך <b>{dur(p.remaining)}</b> · מוכן בערך ב־<b>{clock(p.finish)}</b>
                {!p.measured && " (הערכה ראשונית, מתדייקת אחרי השוט הראשון)"}
              </span>
            </>
          )}
          {p.state === "waiting" && (
            <>
              ⏸ <b>ממתין לך:</b> {p.waiting?.detail || p.waiting?.label}
              <br />
              <span className="muted">השעון עוצר בזמן ההמתנה · אחרי האישור נשאר בערך {dur(p.remaining)}</span>
            </>
          )}
          {p.state === "stopped" && <>⏹ ההפקה נעצרה: {p.why}</>}
        </span>
      </div>
      <div className="prog-bar" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <i style={{ width: `${Math.max(2, pct)}%` }} />
      </div>
      {!compact && <div className="muted small-t">שלבים: {p.steps_done} מתוך {p.steps_total}</div>}
    </div>
  );
}

function ticks(t0: number, t1: number) {
  const span = Math.max(60, t1 - t0);
  const steps = [1, 2, 5, 10, 15, 30, 60, 120, 240, 480].map((m) => m * 60);
  const step = steps.find((s) => span / s <= 7) || 960 * 60;
  const out: number[] = [];
  for (let t = Math.ceil(t0 / step) * step; t <= t1; t += step) out.push(t);
  return out;
}

export default function AgentTimeline({ pid, compact, noHead }: { pid: string; compact?: boolean; noHead?: boolean }) {
  const [d] = usePoll(() => api.get(`/api/projects/${pid}/activity`), 3000, [pid]);
  const [sel, setSel] = useState<any>(null);
  if (!d) return <div className="muted">טוען ציר זמן…</div>;
  const p = d.progress;
  const done = p?.state === "done" || p?.state === "stopped";
  const end = done ? Math.max(d.t1, d.t0 + 60) : Math.max(d.t1, d.finish || 0, d.now);
  const t0 = d.t0;
  const span = Math.max(60, end - t0);
  const x = (t: number) => (100 * (Math.min(end, Math.max(t0, t)) - t0)) / span;
  const seg = (a: number, b: number) => ({ right: `${x(a)}%`, width: `${Math.max(0.4, x(b) - x(a))}%` });
  const nowX = x(d.now);
  const showFuture = p?.state === "running" && d.finish && d.finish > d.now;
  return (
    <div className="atl">
      {!noHead && <ProgressHead p={p} compact={compact} />}
      {d.items.length === 0 && d.stages.length === 0 ? (
        <div className="muted">עוד אין פעילות בהפקה הזאת.</div>
      ) : (
        <div className="atl-grid" dir="rtl">
          <div className="atl-row atl-axis">
            <div className="atl-name" />
            <div className="atl-track">
              {ticks(t0, end).map((t) => (
                <span key={t} className="atl-tick" style={{ right: `${x(t)}%` }}>{clock(t)}</span>
              ))}
            </div>
          </div>
          <div className="atl-row atl-stages">
            <div className="atl-name">שלבים</div>
            <div className="atl-track">
              {d.stages.map((s: any) => (
                <React.Fragment key={s.key}>
                  <span className={`atl-stage s-${s.status}`} style={seg(s.start, s.end || d.now)}
                        title={`${s.label}${s.end ? ` · ${dur(s.end - s.start)}` : " · עכשיו"}`}>
                    {s.label}
                  </span>
                  {[...(s.waits || []), ...(s.waiting_since ? [[s.waiting_since, d.now]] : [])].map((w: number[], i: number) => (
                    <span key={i} className="atl-wait" style={seg(w[0], w[1])} title={`חיכה לאישור שלך ${dur(w[1] - w[0])}`} />
                  ))}
                </React.Fragment>
              ))}
              {showFuture && <span className="atl-future" style={seg(d.now, d.finish)} title={`צפוי להסתיים ב־${clock(d.finish)}`} />}
              {!done && <span className="atl-now" style={{ right: `${nowX}%` }} />}
            </div>
          </div>
          {d.lanes.map((ln: any) => (
            <div key={ln.id} className={`atl-row ${ln.busy ? "busy" : ""}`}>
              <div className="atl-name">
                {ln.busy && <span className="dot-live" />}
                {ln.name}
                {ln.queued > 0 && <span className="atl-q" title="משימות שמחכות בתור">+{ln.queued}</span>}
              </div>
              <div className="atl-track">
                {d.items.filter((i: any) => i.lane === ln.id).map((i: any) => (
                  <button key={i.id} className={`atl-item st-${i.status} k-${i.kind} ${sel?.id === i.id ? "on" : ""}`}
                          style={seg(i.start, i.end || d.now)} onClick={() => setSel(sel?.id === i.id ? null : i)}
                          title={`${i.title} · ${ST[i.status] || i.status} · ${dur((i.end || d.now) - i.start)}`}
                          aria-label={`${ln.name}: ${i.title}`} />
                ))}
                {showFuture && <span className="atl-future faint" style={seg(d.now, d.finish)} />}
                {!done && <span className="atl-now" style={{ right: `${nowX}%` }} />}
              </div>
            </div>
          ))}
        </div>
      )}
      {sel && (
        <div className="atl-detail">
          <b>{d.lanes.find((l: any) => l.id === sel.lane)?.name}</b> · {sel.title}
          {sel.shot ? ` · שוט ${sel.shot}` : ""} · {ST[sel.status] || sel.status} · {clock(sel.start)}
          {sel.end ? `–${clock(sel.end)}` : ""} ({dur((sel.end || d.now) - sel.start)})
          {sel.how ? ` · ${sel.how}` : ""}{sel.attempt > 1 ? ` · ניסיון ${sel.attempt}` : ""}
          {sel.error && <div className="err-t">{sel.error}</div>}
        </div>
      )}
      {!compact && (
        <div className="atl-legend muted small-t">
          <span><i className="lg st-done" /> הסתיים</span>
          <span><i className="lg st-running" /> עובד עכשיו</span>
          <span><i className="lg st-failed" /> נכשל</span>
          <span><i className="lg wait" /> מחכה לאישור שלך או לסטודיו AI</span>
          <span><i className="lg future" /> עד הסיום המשוער</span>
          <span>לחיצה על פס מציגה פרטים</span>
        </div>
      )}
    </div>
  );
}
