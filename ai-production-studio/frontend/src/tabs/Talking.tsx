import React, { useEffect, useState } from "react";
import { api, dataUrl, verdictHe } from "../api";
import type { TabProps } from "../pages/Project";
import { Empty, Select, run, usePoll } from "../ui";

const ASPECTS = [
  { v: "9:16", l: "9:16 — ריל / טיקטוק / שורטס" },
  { v: "1:1", l: "1:1 — ריבוע" },
  { v: "4:5", l: "4:5 — פיד אינסטגרם" },
  { v: "16:9", l: "16:9 — אופקי" },
];
const FILLS = [
  { v: "blur", l: "רקע מטושטש מאחור (בלי פסים)" },
  { v: "crop", l: "חיתוך למילוי המסך" },
  { v: "pad", l: "פסים שחורים" },
];

function Check(p: { on: boolean; set: (v: boolean) => void; label: string; disabled?: boolean; note?: string }) {
  return (
    <label className="row" style={{ opacity: p.disabled ? 0.5 : 1 }}>
      <input type="checkbox" checked={p.on && !p.disabled} disabled={p.disabled} onChange={(e) => p.set(e.target.checked)} />
      {p.label}
      {p.note && <span className="muted">({p.note})</span>}
    </label>
  );
}

export default function TalkingTab({ pid, doc, reload }: TabProps) {
  const vids = doc.assets.filter((a: any) => a.type === "video" && a.origin === "upload" && a.meta?.has_audio);
  const [info, setInfo] = useState<any>(null);
  const [aid, setAid] = useState("");
  const [o, setO] = useState<any>(null);
  const loadInfo = () => api.get("/api/speech").then((r) => { setInfo(r); setO((x: any) => x || { ...r.defaults }); });
  useEffect(() => { loadInfo(); }, []);
  useEffect(() => { if (!aid && vids.length) setAid(vids[vids.length - 1].id); }, [vids.length]);
  const [jobs, reloadJobs] = usePoll(() => api.get(`/api/jobs?project_id=${pid}`), 2000, [pid]);
  const job = (jobs?.jobs || []).find((j: any) => j.type === "talking_short");
  const busy = job && ["queued", "running"].includes(job.status);
  useEffect(() => { if (job?.status === "succeeded") reload(); }, [job?.status]);
  if (!info || !o) return <div className="muted">טוען…</div>;
  const ready = info.status.ready;
  const set = (k: string) => (v: any) => setO({ ...o, [k]: v });
  const tk = doc.talking;
  const exp = (doc.exports || []).filter((e: any) => e.talking_report).slice(-1)[0];
  const rep = tk?.report;

  const start = async () => {
    await run(api.post(`/api/projects/${pid}/talking`, { asset_id: aid, options: o }), "השורט נכנס לתור");
    reloadJobs();
  };
  const pick = async (e: any, m: any) => {
    await run(api.post("/api/speech/select", { python: e.python, engine: e.engine, model: m.path }), "מנוע התמלול נבחר");
    loadInfo();
  };

  return (
    <div className="col">
      <div className="panel">
        <h3>שורט מדבר — מסרטון שבו אתה מדבר למצלמה לקליפ קצר מוכן לרשתות</h3>
        <p className="muted">
          הכול רץ על המחשב שלך. אפשר לבקש גם בצ׳אט: ״תעשה מזה שורט בלי כתוביות״.
        </p>
        {!vids.length ? (
          <Empty>אין סרטון עם קול בפרויקט. גרור סרטון לצ׳אט או לטאב מדיה.</Empty>
        ) : (
          <>
            <div className="row">
              <span>סרטון:</span>
              <Select value={aid} label="סרטון" onChange={setAid}
                options={vids.map((a: any) => ({ v: a.id, l: `${a.filename} (${Math.round(a.meta?.duration || 0)} ש׳)` }))} />
            </div>
            <div className="row" style={{ marginTop: 8, flexWrap: "wrap", gap: 16 }}>
              <Check on={o.transcribe} set={(v) => setO({ ...o, transcribe: v, captions: v ? o.captions : false })}
                label="תמלול" disabled={!ready} note={ready ? info.status.label : "אין מנוע תמלול — ראה למטה"} />
              <Check on={o.captions} set={set("captions")} label="כתוביות צרובות (עד 3 מילים)" disabled={!ready || !o.transcribe} />
              <Check on={o.remove_silence} set={set("remove_silence")} label="הוצאת שתיקות" />
              <Check on={o.remove_retakes} set={set("remove_retakes")} label="הוצאת טייקים חוזרים ו״רגע / עוד פעם״" disabled={!ready || !o.transcribe} />
              <Check on={o.smart} set={set("smart")} label="המודל המקומי מציע מה עוד להוציא" disabled={!ready || !o.transcribe} note="עד שליש מהדיבור" />
              <Check on={o.music} set={set("music")} label="מוזיקת רקע (השיר של הפרויקט, יורדת כשמדברים)" disabled={!doc.music?.asset_id} />
              <Check on={o.thumbnail} set={set("thumbnail")} label="תמונה ממוזערת" />
            </div>
            <div className="row" style={{ marginTop: 8 }}>
              <Select value={o.aspect} label="יחס" options={ASPECTS} onChange={set("aspect")} />
              <Select value={o.fill} label="מילוי" options={FILLS} onChange={set("fill")} />
              <Select value={String(o.loudness)} label="עוצמה" onChange={(v) => setO({ ...o, loudness: Number(v) })}
                options={[{ v: "-14", l: "עוצמה לרשתות −14 LUFS" }, { v: "-16", l: "עוצמה לדיבור −16 LUFS" }]} />
              <span className="spacer" />
              <button className="primary" disabled={!!busy || !aid} onClick={start}>{busy ? "בעבודה…" : "צור שורט"}</button>
            </div>
          </>
        )}
        {job && (
          <div className="note" style={{ marginTop: 8 }}>
            {job.title}: {job.status}
            {busy && <button className="small" style={{ marginInlineStart: 8 }} onClick={async () => { await run(api.post(`/api/jobs/${job.id}/cancel`)); reloadJobs(); }}>עצור</button>}
            <pre className="log">{(job.log || "").split("\n").slice(-12).join("\n")}</pre>
          </div>
        )}
      </div>

      {rep && (
        <div className="panel">
          <h3>תוצאה אחרונה</h3>
          <p>{rep.source} · {rep.source_duration?.toFixed(1)} ש׳ → {rep.output_duration?.toFixed(1)} ש׳ · {rep.segments} קטעים · {rep.captions} כתוביות</p>
          {exp && <video src={dataUrl(exp.path)} controls style={{ maxHeight: 480, maxWidth: "100%" }} poster={dataUrl(exp.poster)} />}
          {exp?.verification?.rounds && (
            <table>
              <thead><tr><th>בדיקה</th>{exp.verification.rounds.map((r: any) => <th key={r.round}>סבב {r.round}</th>)}</tr></thead>
              <tbody>
                {exp.verification.rounds[0].checks.map((c: any, i: number) => (
                  <tr key={i}>
                    <td>{c.name}</td>
                    {exp.verification.rounds.map((r: any) => (
                      <td key={r.round}><span className={`badge b-${r.checks[i]?.status}`}>{verdictHe(r.checks[i]?.status)}</span> {r.checks[i]?.detail}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {rep.removed?.length > 0 && (
            <>
              <h4>מה הוצא ולמה</h4>
              <ul>{rep.removed.map((x: any, i: number) => <li key={i}>״{x.text}״ (<span dir="ltr">{x.start.toFixed(1)}–{x.end.toFixed(1)}</span>) — {x.why}</li>)}</ul>
            </>
          )}
          {(rep.notes || []).map((n: string, i: number) => <div key={i} className="note">{n}</div>)}
        </div>
      )}

      <div className="panel">
        <h3>מנוע תמלול</h3>
        {ready ? <p>פעיל: {info.status.label}</p> : <p className="muted">{info.status.reason_he}</p>}
        {info.engines.length === 0 ? (
          <p className="muted">
            לא נמצא מנוע תמלול מותקן. להתקנה: הפעל את Install-Speech.command מתיקיית האולפן. הוא מציג מקור, גרסה,
            גודל ותיקיית יעד, ומתקין רק אחרי שתאשר. אם Uno כבר מותקן אצלך, המנוע שלו יזוהה כאן אוטומטית.
          </p>
        ) : (
          info.engines.map((e: any) => (
            <div key={e.python + e.engine} className="note">
              {e.engine === "faster" ? "faster-whisper" : "mlx-whisper"} {e.version} · {e.label}
              <div className="muted" style={{ direction: "ltr", textAlign: "left" }}>{e.python}</div>
              {e.models.length === 0 ? <div className="muted">אין מודל מוכן על הדיסק למנוע הזה</div> :
                e.models.map((m: any) => (
                  <div key={m.path} className="row">
                    <span>{m.label}</span>
                    <button className="small" onClick={() => pick(e, m)}>בחר</button>
                  </div>
                ))}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
