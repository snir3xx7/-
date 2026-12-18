import React, { useEffect, useState } from "react";
import { fileUrl } from "../api";

// "Behind the scenes": the production as it happens. Every render try of every shot with its real stage and step
// (LTX reports them while it draws), the take as soon as it exists, the quality check and why a take was drawn
// again, then the edit and the film. Only what the server measured; nothing here is simulated.

const mmss = (s: number) => {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`;
};
const ENG: Record<string, string> = { ltx: "LTX", comfyui: "Wan (ComfyUI)", h3: "MiniMax H3", mlx: "MLX" };
const VERDICT: Record<string, string> = { pass: "ok", needs_review: "warn", rejected: "bad" };

function Attempt({ a, n, pid, now }: { a: any; n: number; pid: string; now: number }) {
  const running = a.status === "running";
  const el = a.started ? (a.finished || now) - a.started : 0;
  const lv = a.live || null;
  let pct: number | null = null, left: number | null = null;
  if (lv?.steps) pct = Math.min(100, Math.round((100 * (lv.step || 0)) / lv.steps));
  if (lv?.left_s != null && lv.left_at) left = lv.left_s - (now - lv.left_at);
  else if (running && a.typical_s) left = a.typical_s - el;
  // engines that report no steps (ComfyUI, H3): time spent against the time it usually takes on this computer
  const bar = pct != null ? pct : running && a.typical_s ? Math.min(95, Math.round((100 * el) / a.typical_s)) : null;
  const icon = running ? "🎨" : a.status === "succeeded" ? "🎞" : a.status === "failed" ? "❌" : a.status === "cancelled" ? "⏹" : "⏳";
  return (
    <li className={`bts-item ${a.status}`} data-job={a.job_id}>
      <div className="bts-dot">{icon}</div>
      <div className="bts-body">
        <div className="row" style={{ justifyContent: "space-between", gap: 8 }}>
          <b>ניסיון {n}{a.engine ? ` · ${ENG[a.engine] || a.engine}` : ""}</b>
          <span className="bts-time">
            {a.started ? (running ? `⏱ ${mmss(el)}` : mmss(el)) : "ממתין בתור"}
          </span>
        </div>
        {running && (
          <>
            <div className="bts-stage">
              {lv?.stage || "מצייר את הווידאו"}
              {lv?.steps ? ` · צעד ${lv.step}/${lv.steps}` : ""}
              {left != null && left > 0 ? ` · נשארו בערך ${mmss(left)}` : ""}
            </div>
            {bar != null && (
              <div className="bts-bar" title={pct != null ? "התקדמות שהמנוע מדווח" : "לפי הזמן הרגיל במחשב הזה"}>
                <i style={{ width: `${bar}%` }} className={pct == null ? "est" : ""} />
              </div>
            )}
            {lv?.preview && (
              <div className="bts-preview">
                <img src={fileUrl(pid, lv.preview)} alt="תצוגה חיה של הקטע בזמן הציור" />
                <span>👁 כך הקטע נראה עכשיו, באמצע הציור</span>
              </div>
            )}
            {lv?.done?.length > 0 && (
              <div className="bts-done">
                {lv.done.map((d: any, i: number) => <span key={i}>✓ {d.stage} ({d.seconds.toFixed(1)} ש׳)</span>)}
              </div>
            )}
          </>
        )}
        {(a.take || a.verdict || a.status === "succeeded") && (
          <div className="bts-result">
            {a.take && <video src={fileUrl(pid, a.take)} muted loop playsInline autoPlay className="bts-take"
                              onClick={(e) => { const v = e.currentTarget; v.paused ? v.play() : v.pause(); }} />}
            <div className="bts-body">
              {a.status === "succeeded" && !a.verdict && <div className="bts-stage">🔍 בודק איכות…</div>}
              {a.verdict && (
                <div className={`bts-qc ${VERDICT[a.verdict] || ""}`}>
                  {a.verdict === "pass" ? "✅" : a.verdict === "rejected" ? "❌" : "🔁"} בקרת איכות: {a.verdict_he || a.verdict}
                  {a.note && a.verdict !== "pass" && <div className="bts-note">{a.note}</div>}
                </div>
              )}
            </div>
          </div>
        )}
        {a.error && <div className="bts-note warn">{a.error}</div>}
      </div>
    </li>
  );
}

export default function BehindScenes({ st, pid }: { st: any; pid: string }) {
  const lv = st?.live;
  // a one-second clock, anchored to the server's time so a wrong computer clock does not skew it
  const [tick, setTick] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setTick(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const [anchor, setAnchor] = useState<[number, number]>([0, 0]);
  useEffect(() => { if (lv?.now) setAnchor([lv.now, Date.now()]); }, [lv?.now]);
  if (!lv) return null;
  const now = anchor[0] ? anchor[0] + (tick - anchor[1]) / 1000 : lv.now;
  const total = lv.started ? (lv.finished || now) - lv.started : 0;
  const edit = lv.edit || [];
  const prev = edit.filter((e: any) => e.type === "render_preview").pop();
  const film = edit.filter((e: any) => e.type === "render_film").pop();
  const jobLine = (e: any, label: string, icon: string) => e && (
    <li className={`bts-item ${e.status}`}>
      <div className="bts-dot">{e.status === "running" ? "⏳" : icon}</div>
      <div className="bts-body" style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
        <b>{label}</b>
        <span className="bts-time">
          {e.started ? mmss((e.finished || now) - e.started) : "ממתין"}
        </span>
      </div>
    </li>
  );
  return (
    <details className="bts" open>
      <summary>
        <span>🎬 מאחורי הקלעים · בזמן אמת</span>
        {lv.started && <span className="bts-clock">{lv.finished && st.film ? "זמן כולל" : "⏱"} {mmss(total)}</span>}
      </summary>
      <ol className="bts-list">
        <li className="bts-item succeeded">
          <div className="bts-dot">📷</div>
          <div className="bts-body">
            <b>התמונה נבדקה</b>
            {st.check && <div className="bts-stage">
              {st.check.people != null ? `אנשים בתמונה: ${Array.isArray(st.check.people) ? st.check.people.length : st.check.people}` : ""}
              {st.check.width ? ` · ${st.check.width}×${st.check.height}` : ""}
            </div>}
          </div>
        </li>
        <li className="bts-item succeeded">
          <div className="bts-dot">✂️</div>
          <div className="bts-body">
            <b>נחתכו פריימי פתיחה אנכיים מהתמונה</b>
            <div className="bts-frames">
              {st.shots.filter((s: any) => s.frame).map((s: any) => (
                <img key={s.id} src={fileUrl(pid, s.frame)} alt={`פריים ${s.id}`} />
              ))}
            </div>
          </div>
        </li>
        {st.shots.map((s: any) => (
          <li key={s.id} className="bts-group">
            <div className="bts-gtitle">{s.id} · {s.title}</div>
            <ol className="bts-list">
              {(lv.shots[s.id] || []).map((a: any, i: number) => <Attempt key={a.job_id} a={a} n={i + 1} pid={pid} now={now} />)}
              {!(lv.shots[s.id] || []).length && <li className="bts-item"><div className="bts-dot">⏸</div><div className="bts-body">ממתין לתורו</div></li>}
            </ol>
          </li>
        ))}
        {jobLine(prev, "עריכה גסה: השוטים מחוברים לטיוטה", "✂️")}
        {jobLine(film, "רנדר סופי ובדיקת הקובץ", "🎞")}
        {st.film && (
          <li className="bts-item succeeded">
            <div className="bts-dot">🎉</div>
            <div className="bts-body"><b>הסרטון מוכן{lv.finished ? ` · ${mmss(total)} מההתחלה` : ""}</b></div>
          </li>
        )}
      </ol>
    </details>
  );
}
