import React, { useState } from "react";
import { api, fileUrl, fmt, ORIGIN_HE } from "../api";
import type { TabProps } from "../pages/Project";
import { Empty, Modal, run, Select } from "../ui";
import { patchSection } from "./Docs";
import { StaleNote, useStale } from "./Board";

function Reframe({ pid, doc, reload, onClose }: any) {
  const [prev, setPrev] = useState<any[] | null>(null);
  const tl = doc.timeline;
  const load = async () => setPrev((await run(api.post(`/api/projects/${pid}/timeline/reframe-previews`))) || []);
  React.useEffect(() => {
    load();
  }, []);
  const save = async (shot: string, patch: any) => {
    const next = { ...tl, video: tl.video.map((c: any) => (c.shot_id === shot ? { ...c, ...patch } : c)) };
    await run(patchSection(pid, "timeline", next, `מסגור אנכי ${shot}`));
    await reload();
    load();
  };
  return (
    <Modal title="ייצוא אנכי 9:16 — בדיקת חיתוך לכל שוט" wide onClose={onClose}>
      <p className="muted">המסגרת הצהובה היא מה שיישאר בגרסה האנכית. הזז ואשר כל שוט — אין ייצוא בחיתוך עיוור.</p>
      {!prev && <div>מכין תמונות…</div>}
      <div className="cards">
        {(prev || []).map((p: any) => {
          const c = tl.video.find((x: any) => x.shot_id === p.shot_id);
          return (
            <div key={p.shot_id} className="panel">
              <b>{p.shot_id}</b>
              <img className="thumb" style={{ aspectRatio: "auto" }} src={`/api/data/${p.path}?t=${Date.now()}`} alt="" />
              <input type="range" min={0} max={1} step={0.05} defaultValue={c.reframe_x ?? 0.5} aria-label="מיקום אופקי"
                onMouseUp={(e) => save(p.shot_id, { reframe_x: Number((e.target as HTMLInputElement).value), reframe_reviewed: false })}
                onKeyUp={(e) => save(p.shot_id, { reframe_x: Number((e.target as HTMLInputElement).value), reframe_reviewed: false })} />
              <label className="row">
                <input type="checkbox" checked={!!c.reframe_reviewed} onChange={(e) => save(p.shot_id, { reframe_reviewed: e.target.checked })} />
                בדקתי — החומר החשוב בתוך המסגרת
              </label>
            </div>
          );
        })}
      </div>
      <button
        className="primary"
        disabled={!tl.video.every((c: any) => c.reframe_reviewed)}
        onClick={async () => {
          await run(api.post(`/api/projects/${pid}/timeline/render`, { aspect: "9:16" }), "ייצוא אנכי נכנס לתור");
          onClose();
        }}
      >
        ייצא גרסה אנכית
      </button>
    </Modal>
  );
}

export default function EditTab({ pid, doc, reload }: TabProps) {
  const tl = doc.timeline;
  const [sel, setSel] = useState<string | null>(null);
  const [reframe, setReframe] = useState(false);
  const [txt, setTxt] = useState({ text: "", start: 0, end: 2 });
  const [burnNew, setBurnNew] = useState(true);
  const stale = useStale(pid, doc);
  const save = async (next: any, label: string) => {
    await run(patchSection(pid, "timeline", next, label));
    reload();
  };
  const build = async () => {
    if (tl && !confirm("לבנות מחדש את ציר הזמן מהטייקים הנבחרים? קליפים נעולים יישמרו; הגרסה הקודמת נשמרת.")) return;
    await run(api.post(`/api/projects/${pid}/timeline/build`), "ציר זמן נבנה");
    reload();
  };
  if (!tl)
    return (
      <div className="col">
        <Empty>
          אין עדיין עריכה. בנה ציר זמן מהטייקים הנבחרים (רק טייקים שעברו בקרת איכות או שאישרת ידנית).
          <div style={{ marginTop: 8 }}>
            <button className="primary" onClick={build}>בנה ציר זמן</button>
          </div>
        </Empty>
      </div>
    );
  const W = 1000;
  const total = Math.max(tl.duration, 0.1);
  const x = (t: number) => (t / total) * W;
  const clip = tl.video.find((c: any) => c.id === sel);
  const assets = Object.fromEntries(doc.assets.map((a: any) => [a.id, a]));
  const updClip = (patch: any, label: string) =>
    save({ ...tl, video: tl.video.map((c: any) => (c.id === sel ? { ...c, ...patch } : c)) }, label);
  const updAudio = (id: string, patch: any) =>
    save({ ...tl, audio: tl.audio.map((a: any) => (a.id === id ? { ...a, ...patch } : a)) }, "מיקס: " + Object.keys(patch).join(","));
  const moveClip = (d: number) => {
    const i = tl.video.findIndex((c: any) => c.id === sel);
    const j = i + d;
    if (j < 0 || j >= tl.video.length || tl.video[i].locked || tl.video[j].locked) return;
    const v = [...tl.video];
    [v[i], v[j]] = [v[j], v[i]];
    save({ ...tl, video: v }, "הזזת קליפ");
  };
  const preview = doc.production?.preview;
  const demo = (tl.origin_summary || {}).demo;
  return (
    <div className="col">
      <StaleNote stale={stale} doc={doc} />
      <div className="row">
        <button onClick={build}>בנה מחדש מהטייקים</button>
        <button onClick={async () => { await run(api.post(`/api/projects/${pid}/timeline/preview`), "תצוגה קלה בתור"); }}>תצוגה קלה</button>
        <button className="primary" disabled={tl.issues?.some((i: any) => i.kind === "short_take")} onClick={async () => { await run(api.post(`/api/projects/${pid}/timeline/render`, {}), "רנדר סופי בתור"); }}>
          רנדר סופי {tl.aspect}
        </button>
        <button disabled={tl.aspect === "9:16"} onClick={() => setReframe(true)}>ייצוא אנכי 9:16…</button>
        <span className="muted">
          {fmt(tl.duration)} ש׳ · {tl.video.length} קליפים · {tl.audio.length} ערוצי אודיו
        </span>
      </div>
      {demo ? <div className="demo-note">{demo} קליפים מבוססי נכסי דמו סינתטיים — הסרט יסומן DEMO FOOTAGE.</div> : null}
      {tl.issues?.length > 0 && (
        <div className="blocker">
          <b>בעיות פתוחות בציר הזמן:</b>
          {tl.issues.map((i: any, k: number) => <div key={k}>• {i.he}</div>)}
        </div>
      )}
      <div className="tl" aria-label="ציר זמן רב־שכבתי">
        <div className="ruler" style={{ width: W }}>
          {Array.from({ length: Math.floor(total) + 1 }, (_, i) => i).filter((i) => i % 2 === 0).map((i) => (
            <span key={i} style={{ left: x(i) }}>{i}s</span>
          ))}
        </div>
        <div className="track" style={{ width: W }}>
          <span className="label">V1</span>
          {tl.video.map((c: any) => (
            <div key={c.id} role="button" tabIndex={0} aria-label={`קליפ ${c.shot_id}`}
              className={`clip ${c.origin === "demo" ? "demo" : ""} ${sel === c.id ? "sel" : ""} ${c.locked ? "locked" : ""}`}
              style={{ left: x(c.start), width: Math.max(3, x(c.dur) - 1) }}
              onClick={() => setSel(c.id)} onKeyDown={(e) => e.key === "Enter" && setSel(c.id)}
              title={c.reason}>
              {c.transition_in.type !== "cut" ? "◢ " : ""}{c.shot_id}{c.locked ? " 🔒" : ""}
            </div>
          ))}
        </div>
        {tl.audio.map((a: any) => (
          <div key={a.id} className="track" style={{ width: W }}>
            <span className="label">{a.role}</span>
            <div className="clip audio" style={{ left: x(a.start || 0), width: Math.max(3, x(Math.min(a.dur, total - (a.start || 0)))) }}>
              {assets[a.asset_id]?.filename} · vol {a.volume}
              {a.mute ? " (מושתק)" : ""}
            </div>
          </div>
        ))}
        {(tl.text || []).length > 0 && (
          <div className="track" style={{ width: W }}>
            <span className="label">T</span>
            {tl.text.map((t: any, i: number) => (
              <div key={i} className="clip text" style={{ left: x(t.start), width: Math.max(3, x(t.end - t.start)) }}>{t.text}</div>
            ))}
          </div>
        )}
      </div>
      {!clip && <div className="muted small-t" style={{ margin: "4px 0 8px" }}>💡 לחיצה על קליפ בציר הזמן פותחת אותו לעריכה.</div>}
      <div className={clip ? "grid2" : ""}>
        {clip && <div className="panel">
          <h3>קליפ נבחר</h3>
          {!clip ? null : (
            <div className="col">
              <div className="row">
                <b>{clip.shot_id}</b>
                <span className={`badge ${clip.origin === "demo" ? "b-demo" : ""}`}>{ORIGIN_HE[clip.origin] || clip.origin}</span>
                <button className="small" onClick={() => updClip({ locked: !clip.locked }, `${clip.locked ? "ביטול נעילת" : "נעילת"} קליפ ${clip.shot_id}`)}>
                  {clip.locked ? "🔒 בטל נעילה" : "🔓 נעל בציר הזמן"}
                </button>
                <button className="small" disabled={clip.locked} onClick={() => moveClip(-1)}>◀ מוקדם</button>
                <button className="small" disabled={clip.locked} onClick={() => moveClip(1)}>מאוחר ▶</button>
              </div>
              <div className="muted">החלטת עורך: {clip.reason}</div>
              <div className="muted">מעבר: {clip.transition_in.type} — {clip.transition_in.reason}</div>
              {clip.exposure ? <div className="muted">תיקון חשיפה: {clip.exposure}</div> : null}
              <div className="field">
                <label>נקודת כניסה (ש׳)</label>
                <input type="number" step="0.05" min={0} disabled={clip.locked} defaultValue={clip.in} key={clip.id + clip.in}
                  onBlur={(e) => {
                    const v = Number(e.target.value);
                    if (v + clip.dur > clip.src_dur + 0.001) return alert("אין מספיק חומר בטייק לנקודת כניסה זו");
                    if (v !== clip.in) updClip({ in: v }, `נקודת כניסה ${clip.shot_id}`);
                  }} />
              </div>
              <div className="field">
                <label>משך (ש׳)</label>
                <input type="number" step="0.05" min={0.2} disabled={clip.locked} defaultValue={clip.dur} key={clip.id + "d" + clip.dur}
                  onBlur={(e) => {
                    const v = Number(e.target.value);
                    if (clip.in + v > clip.src_dur + 0.001) return alert("לא נמתח טייק מעבר לאורכו");
                    if (v !== clip.dur) updClip({ dur: v }, `משך ${clip.shot_id}`);
                  }} />
              </div>
              <div className="field">
                <label>מעבר כניסה</label>
                <Select value={clip.transition_in.type === "dissolve" ? `dissolve:${clip.transition_in.style || "fade"}` : clip.transition_in.type} disabled={clip.locked}
                  options={[{ v: "cut", l: "חיתוך נקי" }, { v: "dissolve:fade", l: "דיזולב" }, { v: "dissolve:fadeblack", l: "דרך שחור" },
                    { v: "dissolve:fadewhite", l: "הבזק לבן" }, { v: "dissolve:smoothleft", l: "החלקה" }, { v: "dissolve:circleopen", l: "עיגול נפתח" },
                    { v: "fade_from_black", l: "מהשחור (רק לראשון)" }]}
                  onChange={(v) => {
                    const [type, style] = v.split(":");
                    const dur = type === "cut" ? 0 : style === "fadewhite" ? 0.25 : 0.5;
                    updClip({ transition_in: { type, style, dur, reason: "בחירה ידנית" } }, `מעבר ${clip.shot_id}`);
                  }} />
              </div>
              <div className="field">
                <label>החלף טייק</label>
                <Select value={clip.take_id} disabled={clip.locked}
                  options={doc.takes.filter((t: any) => t.shot_id === clip.shot_id).map((t: any) => ({ v: t.id, l: `${t.id} · ${t.qc?.verdict_he || "ללא בקרה"}` }))}
                  onChange={(v) => {
                    const t = doc.takes.find((x: any) => x.id === v);
                    updClip({ take_id: v, asset_id: t.asset_id, origin: t.origin }, `החלפת טייק ${clip.shot_id}`);
                  }} />
              </div>
              {assets[clip.asset_id]?.type === "video" && <video src={fileUrl(pid, assets[clip.asset_id].path) + `#t=${clip.in},${clip.in + clip.dur}`} controls preload="metadata" style={{ maxHeight: 260, width: "auto", maxWidth: "100%" }} />}
            </div>
          )}
        </div>}
        <div className="panel">
          <h3>מיקס</h3>
          {tl.audio.length === 0 && <div className="muted">אין אודיו. העלה שיר/קריינות (בחר סוג בהעלאה).</div>}
          {tl.audio.map((a: any) => (
            <div key={a.id} className="col" style={{ borderBottom: "1px solid var(--line)", paddingBottom: 6 }}>
              <b>{a.role} · {assets[a.asset_id]?.filename}</b>
              {a.note && <div className="muted">{a.note}</div>}
              <div className="row">
                <label>עוצמה <input type="number" step="0.05" min={0} max={2} defaultValue={a.volume} style={{ width: 70 }} onBlur={(e) => Number(e.target.value) !== a.volume && updAudio(a.id, { volume: Number(e.target.value) })} /></label>
                <label>כניסה (fade) <input type="number" step="0.1" min={0} defaultValue={a.fade_in || 0} style={{ width: 60 }} onBlur={(e) => updAudio(a.id, { fade_in: Number(e.target.value) })} /></label>
                <label>יציאה (fade) <input type="number" step="0.1" min={0} defaultValue={a.fade_out || 0} style={{ width: 60 }} onBlur={(e) => updAudio(a.id, { fade_out: Number(e.target.value) })} /></label>
                <label><input type="checkbox" checked={!!a.mute} onChange={(e) => updAudio(a.id, { mute: e.target.checked })} /> השתק</label>
                {a.role === "song" && <label><input type="checkbox" checked={!!a.duck_under_vo} onChange={(e) => updAudio(a.id, { duck_under_vo: e.target.checked })} /> הנמכה תחת קריינות</label>}
              </div>
            </div>
          ))}
          <p className="muted">מגביל עוצמה מופעל רק במיקס של כמה ערוצים או בהגברה, כדי למנוע עיוות. בדיקת שיא מתבצעת על הקובץ הסופי.</p>
          <h3>טקסט וכתוביות</h3>
          <label className="row">
            <input type="checkbox" checked={!!tl.subtitles?.enabled} onChange={(e) => save({ ...tl, subtitles: { ...(tl.subtitles || {}), enabled: e.target.checked } }, "כתוביות")} />
            הפק קובץ כתוביות SRT לצד הסרט (לא ברירת מחדל)
          </label>
          {(tl.text || []).map((t: any, i: number) => (
            <div key={i} className="row">
              <span dir="ltr">{fmt(t.start)}–{fmt(t.end)}</span>: {t.text} {t.kind === "title" ? "(כותרת)" : ""} {t.burn ? "· צרוב" : "· קובץ כתוביות בלבד"}
              <button className="small" onClick={() => save({ ...tl, text: tl.text.filter((_: any, k: number) => k !== i) }, "הסרת טקסט")}>הסר</button>
            </div>
          ))}
          <div className="row">
            <input placeholder="טקסט" aria-label="טקסט" value={txt.text} onChange={(e) => setTxt({ ...txt, text: e.target.value })} style={{ width: 160 }} />
            <input type="number" aria-label="התחלה" value={txt.start} onChange={(e) => setTxt({ ...txt, start: Number(e.target.value) })} style={{ width: 60 }} />
            <input type="number" aria-label="סוף" value={txt.end} onChange={(e) => setTxt({ ...txt, end: Number(e.target.value) })} style={{ width: 60 }} />
            <button disabled={!txt.text || txt.end <= txt.start} onClick={() => save({ ...tl, text: [...(tl.text || []), { ...txt, kind: "subtitle", burn: burnNew }] }, "הוספת טקסט")}>הוסף</button>
            <label className="row"><input type="checkbox" checked={burnNew} onChange={(e) => setBurnNew(e.target.checked)} /> צרוב בתוך הווידאו</label>
          </div>
        </div>
      </div>
      {preview && (
        <div className="panel">
          <h3>תצוגה קלה אחרונה</h3>
          <video src={`/api/data/${preview.path}`} controls style={{ maxHeight: 300, width: "auto", maxWidth: "100%", display: "block" }} />
        </div>
      )}
      <div className="panel">
        <h3>החלטות עורך</h3>
        {tl.video.map((c: any) => (
          <div key={c.id} className="muted">• {c.shot_id}: {c.reason}; מעבר: {c.transition_in.reason}</div>
        ))}
        {(tl.decisions || []).map((d: string, i: number) => <div key={i} className="muted">• {d}</div>)}
      </div>
      {reframe && <Reframe pid={pid} doc={doc} reload={reload} onClose={() => setReframe(false)} />}
    </div>
  );
}
