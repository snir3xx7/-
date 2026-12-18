import React, { useEffect, useRef, useState } from "react";
import { api, fileUrl, fmt } from "../api";
import { UploadZone } from "../Chat";
import type { TabProps } from "../pages/Project";
import { Editable, Empty, run } from "../ui";
import { patchSection } from "./Docs";

function Wave({ an, audio }: { an: any; audio: React.RefObject<HTMLAudioElement> }) {
  const c = useRef<HTMLCanvasElement>(null);
  const [t, setT] = useState(0);
  useEffect(() => {
    const el = audio.current;
    if (!el) return;
    const f = () => setT(el.currentTime);
    el.addEventListener("timeupdate", f);
    return () => el.removeEventListener("timeupdate", f);
  }, [audio.current]);
  useEffect(() => {
    const cv = c.current;
    if (!cv) return;
    const W = (cv.width = cv.clientWidth * 2);
    const H = (cv.height = 280);
    const g = cv.getContext("2d")!;
    g.clearRect(0, 0, W, H);
    const dur = an.duration;
    const x = (s: number) => (s / dur) * W;
    const cols = ["#22324d", "#2b2340", "#203a33", "#3a2f20", "#322036"];
    an.sections.forEach((s: any, i: number) => {
      g.fillStyle = cols[i % cols.length];
      g.fillRect(x(s.start), 0, x(s.end) - x(s.start), H);
      g.fillStyle = "#cfd6e6";
      g.font = "22px sans-serif";
      g.fillText(`${s.label}${s.label_source === "estimate" ? "?" : ""}`, x(s.start) + 6, 26);
    });
    g.fillStyle = "#8fb3ff";
    const n = an.waveform.length;
    an.waveform.forEach((p: number, i: number) => {
      const h = p * (H - 60);
      g.fillRect((i / n) * W, H / 2 + 10 - h / 2, Math.max(1, W / n - 0.5), h);
    });
    g.fillStyle = "rgba(255,255,255,0.35)";
    an.beats.forEach((b: number) => g.fillRect(x(b), H - 14, 2, 14));
    g.fillStyle = "#ffcf5c";
    an.accents.forEach((a: number) => {
      g.beginPath();
      g.arc(x(a), 46, 6, 0, Math.PI * 2);
      g.fill();
    });
    g.fillStyle = "rgba(255,107,107,0.35)";
    an.silences.forEach((s: any) => g.fillRect(x(s.start), 0, x(s.end) - x(s.start), H));
    g.fillStyle = "#ff6b6b";
    g.fillRect(x(t), 0, 2, H);
  }, [an, t]);
  return (
    <canvas
      ref={c}
      className="wave"
      role="img"
      aria-label="גל קול עם מקטעים, פעימות והדגשות"
      onClick={(e) => {
        const r = (e.target as HTMLCanvasElement).getBoundingClientRect();
        if (audio.current) audio.current.currentTime = ((e.clientX - r.left) / r.width) * an.duration;
      }}
    />
  );
}

function MusicMaker({ pid, hasSong }: { pid: string; hasSong: boolean }) {
  const [eng, setEng] = useState<any>(null);
  const [style, setStyle] = useState("");
  const [lyrics, setLyrics] = useState("");
  const [secs, setSecs] = useState(30);
  const [replace, setReplace] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.get("/api/music/engine").then(setEng).catch(() => setEng({ ok: false })); }, []);
  if (eng && !eng.ok) return null;  // no ACE-Step on this computer: nothing to offer
  const go = async () => {
    setBusy(true);
    const r = await run(api.post(`/api/projects/${pid}/music/generate`,
      { prompt: style, lyrics, duration: secs, replace: hasSong && replace }),
      hasSong && !replace ? "בתור — יישמר בקבצים, השיר הנוכחי נשאר" : "בתור — כשיסתיים ייכנס כשיר של הפרויקט וינותח");
    setBusy(false);
    if (r) setStyle("");
  };
  return (
    <details className="panel" open={!hasSong}>
      <summary><b>🎵 צור מוזיקה במחשב הזה (ACE‑Step)</b></summary>
      <div className="col" style={{ marginTop: 8 }}>
        <input value={style} onChange={(e) => setStyle(e.target.value)} dir="auto"
          placeholder="סגנון: כלים, קצב, מצב רוח (באנגלית עובד הכי טוב) — למשל: warm acoustic guitar, 90 bpm, hopeful" />
        <textarea value={lyrics} onChange={(e) => setLyrics(e.target.value)} rows={3} dir="auto"
          placeholder="מילים (לא חובה). ריק = בלי שירה" />
        <div className="row">
          <label>אורך: <input type="number" min={5} max={eng?.max_s || 240} value={secs}
            onChange={(e) => setSecs(Number(e.target.value) || 30)} style={{ width: 70 }} /> שניות</label>
          {hasSong && (
            <label><input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />
              {" "}להחליף את השיר הנוכחי (הקובץ הישן נשמר)</label>)}
          <span className="grow" />
          <button className="primary" disabled={busy || !style.trim()} onClick={go}>צור</button>
        </div>
        <div className="muted" style={{ fontSize: 12 }}>רץ רק במחשב שלך, בלי שליחה החוצה. ACE‑Step 1.5, רישיון MIT.</div>
      </div>
    </details>
  );
}

export default function MusicTab({ pid, doc, reload }: TabProps) {
  const audio = useRef<HTMLAudioElement>(null);
  const m = doc.music;
  const asset = m && doc.assets.find((a: any) => a.id === m.asset_id);
  const an = m?.analysis;
  const [secs, setSecs] = useState<any[]>([]);
  useEffect(() => setSecs(an?.sections || []), [an]);
  const saveSecs = async (next: any[]) => {
    for (let i = 0; i < next.length - 1; i++) next[i + 1].start = next[i].end;
    await run(patchSection(pid, "music_sections", next, "תיקון מקטעי שיר"), "נשמר");
    reload();
  };
  if (!asset)
    return (
      <div className="col">
        <UploadZone pid={pid} onDone={reload} />
        <Empty>העלה שיר או אודיו (בחר ״שיר / פסקול״) כדי לבנות קליפ לפי המוזיקה.</Empty>
        <MusicMaker pid={pid} hasSong={false} />
      </div>
    );
  return (
    <div className="col">
      <div className="panel">
        <div className="row">
          <h3 className="grow">{asset.filename}</h3>
          {asset.origin === "demo" && <span className="badge b-demo">אות בדיקה סינתטי — לא שיר אמיתי</span>}
          <button onClick={async () => { await run(api.post(`/api/projects/${pid}/music/analyze`, { asset_id: asset.id }), "ניתוח בתור"); }}>
            {an ? "נתח מחדש" : "נתח שיר"}
          </button>
        </div>
        {asset.origin === "generated" && <span className="badge">נוצר ב־ACE‑Step במחשב הזה</span>}
        <audio ref={audio} src={fileUrl(pid, asset.path)} controls style={{ width: "100%" }} />
        {an ? (
          <>
            <Wave an={an} audio={audio} />
            <div className="row muted" style={{ fontSize: 12 }}>
              <span>BPM משוער: <b>{an.tempo.bpm_median ?? "—"}</b> {an.tempo.variable ? "(הקצב משתנה — לא נכפה BPM קבוע)" : "(יציב בערך)"}</span>
              <span>פעימות משוערות: {an.beats.length}</span>
              <span>● הדגשות: {an.accents.map((a: number) => fmt(a)).join(", ")}</span>
              <span>שקטים (נמדד): {an.silences.length ? an.silences.map((s: any) => `${s.start}-${s.end}`).join(", ") : "אין"}</span>
              <span>שיא: {an.peak_dbfs} dBFS (נמדד)</span>
            </div>
            <div className="note">{an.what_was_analyzed_he}</div>
          </>
        ) : (
          <div className="muted">עוד לא נותח.</div>
        )}
      </div>
      {an && (
        <div className="grid2">
          <div className="panel">
            <h3>מקטעים (ניתנים לתיקון)</h3>
            <table>
              <thead>
                <tr><th>תווית</th><th>התחלה</th><th>סוף</th><th>מקור</th><th></th></tr>
              </thead>
              <tbody>
                {secs.map((s: any, i: number) => (
                  <tr key={s.id}>
                    <td>
                      <input defaultValue={s.label} aria-label="תווית מקטע" onBlur={(e) => e.target.value !== s.label && saveSecs(secs.map((x, k) => (k === i ? { ...x, label: e.target.value, label_source: "user" } : x)))} />
                    </td>
                    <td>{fmt(s.start)}</td>
                    <td>
                      {i < secs.length - 1 ? (
                        <input type="number" step="0.1" defaultValue={s.end} aria-label="סוף מקטע" style={{ width: 80 }}
                          onBlur={(e) => Number(e.target.value) !== s.end && saveSecs(secs.map((x, k) => (k === i ? { ...x, end: Number(e.target.value), label_source: "user" } : x)))} />
                      ) : (
                        fmt(s.end)
                      )}
                    </td>
                    <td>{s.label_source === "user" ? "תוקן ידנית" : "השערה"}</td>
                    <td>
                      {i < secs.length - 1 && (
                        <button className="small" onClick={() => saveSecs(secs.filter((_, k) => k !== i + 1).map((x, k) => (k === i ? { ...x, end: secs[i + 1].end } : x)))}>
                          אחד עם הבא
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="panel">
            <h3>מילים (אופציונלי)</h3>
            <p className="muted">משמשות להבנת הסיפור. לא ממציאים מילים שלא זוהו; כתוביות הן בחירה נפרדת.</p>
            <Editable multiline value={m.lyrics || ""} onSave={async (v) => { await patchSection(pid, "lyrics", v); reload(); }} label="מילים" />
          </div>
        </div>
      )}
      {an && (
        <div className="panel">
          <div className="row">
            <h3 className="grow">מפת בימוי</h3>
            <button
              className="primary"
              onClick={async () => {
                if (doc.shots.length && !confirm("לבנות מחדש את השוטים לפי השיר? שוטים נעולים יישמרו; גרסה קודמת נשמרת.")) return;
                await run(api.post(`/api/projects/${pid}/music/board`, { min_shots: 5 }), "נבנו שוטים לפי מבנה השיר");
                reload();
              }}
            >
              בנה מפת בימוי ושוטים לפי השיר
            </button>
          </div>
          {(m.map || []).length === 0 ? (
            <div className="muted">עוד לא נבנתה.</div>
          ) : (
            <table>
              <thead>
                <tr><th>מקטע</th><th>זמן</th><th>רגש</th><th>מה רואים</th><th>תנועה</th><th>צבע</th><th>קצב חיתוך</th></tr>
              </thead>
              <tbody>
                {m.map.map((r: any, i: number) => (
                  <tr key={i}>
                    <td>{r.label}</td>
                    <td><span dir="ltr">{fmt(r.start)}–{fmt(r.end)}</span></td>
                    <td>{r.emotion}</td>
                    <td>
                      <input defaultValue={r.visuals} aria-label="מה רואים" onBlur={async (e) => { if (e.target.value !== r.visuals) { await run(patchSection(pid, "music_map", m.map.map((x: any, k: number) => (k === i ? { ...x, visuals: e.target.value } : x)))); reload(); } }} />
                    </td>
                    <td>{r.motion}</td>
                    <td>{r.color}</td>
                    <td>~{r.cut_pace_s} ש׳ לשוט</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="muted">לא חותכים על כל פעימה: חיתוכים מוצמדים לפעימה רק כשהיא קרובה. סך משכי השוטים = אורך השיר, בלי פערים.</p>
        </div>
      )}
      <MusicMaker pid={pid} hasSong />
    </div>
  );
}
