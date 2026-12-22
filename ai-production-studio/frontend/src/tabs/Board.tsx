import React, { useEffect, useRef, useState } from "react";
import { api, fileUrl, fmt, ORIGIN_HE } from "../api";
import type { TabProps } from "../pages/Project";
import { Badge, Editable, Empty, Modal, run, Select } from "../ui";
import { patchItem, SourceTag } from "./Docs";
import CameraDiagram from "../CameraDiagram";

export const FRAME = ["Extreme wide shot", "Wide shot", "Medium wide shot", "Medium shot", "Medium close-up", "Close-up", "Extreme close-up", "Insert"];
export const ANGLE = ["Eye level", "Low angle", "High angle", "Top-down", "Dutch angle", "Over-the-shoulder"];
export const MOVE = ["Static", "Slow dolly-in", "Dolly-out", "Pan left", "Pan right", "Tilt up", "Tilt down", "Tracking", "Handheld", "Crane up", "Orbit"];
export const LIGHT = ["Soft key light", "Low-key, high contrast", "Golden hour backlight", "Night, practical lights", "Neon accents", "Overcast daylight", "Match lighting reference"];

export function shotThumb(pid: string, doc: any, s: any): string {
  const take = doc.takes.find((t: any) => t.id === s.selected_take);
  const assets = doc.assets;
  if (take) {
    const a = assets.find((x: any) => x.id === take.asset_id);
    if (a?.thumb) return fileUrl(pid, a.thumb);
    if (a?.type === "image") return fileUrl(pid, a.path);
  }
  const sf = s.start_frame && assets.find((x: any) => x.id === s.start_frame);
  if (sf) return fileUrl(pid, sf.thumb || sf.path);
  const look = (doc.lookbook || []).find((i: any) => i.kind === "frame" && i.ref === s.id && i.selected);
  const la = look && assets.find((x: any) => x.id === look.selected);
  if (la) return fileUrl(pid, la.thumb || la.path);
  const rid = s.ref_ids?.[0];
  const r = doc.references.find((x: any) => x.id === rid);
  const a = r && assets.find((x: any) => x.id === r.asset_id);
  return a ? fileUrl(pid, a.thumb || a.path) : "";
}

export function TakeView({ pid, doc, take }: { pid: string; doc: any; take: any }) {
  const a = doc.assets.find((x: any) => x.id === take.asset_id);
  if (!a) return null;
  return a.type === "video" ? (
    <video src={fileUrl(pid, a.path)} controls preload="metadata" style={{ width: "100%" }} />
  ) : (
    <img className="thumb" src={fileUrl(pid, a.path)} alt="" />
  );
}

function TakesModal({ pid, doc, shot, reload, onClose }: any) {
  const takes = doc.takes.filter((t: any) => t.shot_id === shot.id);
  const ref = doc.references.find((r: any) => r.id === shot.ref_ids?.[0]);
  const refA = ref && doc.assets.find((a: any) => a.id === ref.asset_id);
  return (
    <Modal title={`טייקים לשוט ${shot.id}`} onClose={onClose} wide>
      {takes.length === 0 && <Empty>אין טייקים עדיין. ״שלח לעיבוד״ מתפריט השוט.</Empty>}
      {takes.map((t: any) => (
        <div key={t.id} className="panel" style={{ marginBottom: 10 }}>
          <div className="row">
            <b>{t.id}</b>
            <span className={`badge ${t.origin === "demo" ? "b-demo" : ""}`}>{ORIGIN_HE[t.origin] || t.origin}</span>
            {t.qc ? <Badge s={t.qc.verdict === "rejected" ? "rejected" : t.qc.verdict} kind={t.qc.verdict === "pass" ? "pass" : t.qc.verdict === "rejected" ? "fail" : "warn"} /> : <span className="badge">ממתין לבקרה</span>}
            {t.qc && <span>{t.qc.verdict_he}</span>}
            {t.user_approved && <span className="badge b-approved">אושר ידנית</span>}
            {shot.selected_take === t.id && <span className="badge b-take_selected">נבחר</span>}
            <span className="spacer" />
            <button disabled={shot.locked || shot.selected_take === t.id} onClick={async () => { await run(api.post(`/api/projects/${pid}/shots/${shot.id}/action`, { action: "replace_take", take_id: t.id }), "הטייק הוחלף"); reload(); }}>
              בחר טייק זה
            </button>
            <button onClick={async () => { await run(patchItem(pid, "takes", t.id, { user_approved: !t.user_approved })); reload(); }}>
              {t.user_approved ? "בטל אישור ידני" : "אשר ידנית"}
            </button>
          </div>
          <div className="grid2">
            <div>
              <div className="muted">טייק</div>
              <TakeView pid={pid} doc={doc} take={t} />
            </div>
            <div>
              <div className="muted">רפרנס</div>
              {refA ? <img className="thumb" src={fileUrl(pid, refA.thumb || refA.path)} alt="" /> : <Empty>אין רפרנס מקושר</Empty>}
            </div>
          </div>
          {t.qc && (
            <table>
              <tbody>
                {t.qc.technical.checks.map((c: any, i: number) => (
                  <tr key={i}>
                    <td>{c.name}</td>
                    <td><Badge s={c.status} kind={c.status} /></td>
                    <td>{c.detail}{c.at != null ? ` · ב־${fmt(c.at)} ש׳` : ""}</td>
                  </tr>
                ))}
                <tr>
                  <td>בדיקה חזותית</td>
                  <td><Badge s={t.qc.visual.status === "not_performed" ? "לא בוצעה" : t.qc.visual.status} kind={t.qc.visual.status === "pass" ? "pass" : "warn"} /></td>
                  <td>{t.qc.visual.note}</td>
                </tr>
              </tbody>
            </table>
          )}
          <div className="muted mono ltr" style={{ fontSize: 11 }}>
            prompt v{t.prompt_version ?? "?"} · model {t.model} · seed {t.seed ?? "—"} · {JSON.stringify(t.settings)}
          </div>
        </div>
      ))}
    </Modal>
  );
}

// shots with a render waiting or running, read from the server's queue: survives a refresh or a restart
function useRendering(pid: string, reload: () => void) {
  const [busy, setBusy] = useState<Record<string, any>>({});
  const prev = useRef<Record<string, any>>({});
  const load = () => api.get(`/api/projects/${pid}/shots/rendering`).then((m: any) => {
    const was = Object.keys(prev.current);
    prev.current = m || {};
    setBusy(prev.current);
    if (was.some((k) => !(k in prev.current))) reload(); // a render finished: show its take
  }).catch(() => {});
  useEffect(() => {
    load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [pid]);
  return { busy, refresh: load };
}

// shots whose chosen take is older than the shot's prompt/ref/start frame, or whose timeline clip is another take
export function useStale(pid: string, doc: any) {
  const [stale, setStale] = useState<Record<string, { kind: string; he: string }[]>>({});
  useEffect(() => {
    api.get(`/api/projects/${pid}/shots/stale`).then((m: any) => setStale(m || {})).catch(() => {});
  }, [pid, doc]);
  return stale;
}

// one line per out-of-date shot, so the reason is readable on a phone too (no hover there)
export function StaleNote({ stale, doc }: { stale: Record<string, { he: string }[]>; doc: any }) {
  const ids = Object.keys(stale);
  if (!ids.length) return null;
  const name = (id: string) => { const i = doc.shots.findIndex((s: any) => s.id === id); return i >= 0 ? `שוט ${i + 1}` : id; };
  return (
    <div className="stale-note" data-stale-count={ids.length}>
      <b>⚠️ {ids.length === 1 ? "שוט אחד לא מעודכן" : `${ids.length} שוטים לא מעודכנים`}</b>
      {ids.map((id) => <div key={id}>{name(id)}: {stale[id].map((x) => x.he).join(" · ")}</div>)}
    </div>
  );
}

// the shot's own video (Wan Animate: the person whose movement the character copies; footage: the material to cut)
function MotionPick({ doc, s, upd }: any) {
  const vids = doc.assets.filter((a: any) => a.type === "video" && a.origin === "upload");
  if (!vids.length) return null;
  const cur = (s.source_assets || [])[0] || "";
  return (
    <div className="row motion-pick" style={{ fontSize: 12, gap: 6 }} data-motion={s.id}>
      <label title="ב־Wan Animate הדמות מהפריים המאושר זזה כמו האדם בסרטון. בחומר מצולם: הקטע שנחתך לשוט.">
        🎬 סרטון תנועה:{" "}
        <select value={cur} disabled={s.locked} aria-label={`סרטון תנועה לשוט ${s.id}`}
          onChange={(e) => upd({ source_assets: e.target.value ? [e.target.value] : [] })}>
          <option value="">— בלי —</option>
          {vids.map((a: any) => <option key={a.id} value={a.id}>{a.filename}</option>)}
        </select>
      </label>
      {cur && (
        <label>מ־<input type="number" min={0} step={0.5} defaultValue={s.source_in || 0} style={{ width: 56 }} disabled={s.locked}
          aria-label={`נקודת התחלה בסרטון לשוט ${s.id}`}
          onBlur={(e) => { const v = Number(e.target.value) || 0; if (v !== (s.source_in || 0)) upd({ source_in: v }); }} /> ש׳</label>
      )}
    </div>
  );
}

function ShotCard({ pid, doc, s, reload, engine, job, refresh, stale }: any) {
  const [menu, setMenu] = useState(false);
  const [edit, setEdit] = useState(false);
  const [takes, setTakes] = useState(false);
  const upd = async (patch: any) => {
    await run(patchItem(pid, "shots", s.id, patch));
    reload();
  };
  const act = async (action: string, extra: any = {}) => {
    setMenu(false);
    const r: any = await run(api.post(`/api/projects/${pid}/shots/${s.id}/action`, { action, ...extra }),
      action === "render" ? "נשלח לעיבוד" : "בוצע");
    if (r?.already) alert(r.note_he);
    reload();
    refresh?.();
    return r;
  };
  const thumb = shotThumb(pid, doc, s);
  const sel = doc.takes.find((t: any) => t.id === s.selected_take);
  return (
    <div className={`panel shot ${s.locked ? "locked" : ""}`} data-shot={s.id}>
      <div className="head">
        <b>{s.id}</b>
        <span className="muted">
          <span dir="ltr">{fmt(s.start)}–{fmt(s.end)}</span> · {s.duration} ש׳
        </span>
        {job ? (
          <span className={`badge ${job.status === "running" ? "warn" : ""}`} data-render={job.status}>
            {job.status === "running" ? "🎬 ברינדור" : "⏳ בתור"}
          </span>
        ) : <Badge s={s.status} />}
        {stale && <span className="badge warn" data-stale={s.id} title={stale.map((x: any) => x.he).join("\n")}>⚠️ לא מעודכן</span>}
        {s.locked && <span title="נעול">🔒</span>}
        <span className="spacer" />
        <button className="small" aria-haspopup="menu" aria-label={`תפריט שוט ${s.id}`} onClick={() => setMenu(!menu)}>
          ⋯
        </button>
      </div>
      {menu && (
        <div className="menu" role="menu">
          <button role="menuitem" onClick={() => { setEdit(!edit); setMenu(false); }}>ערוך</button>
          <button role="menuitem" onClick={() => act(s.locked ? "unlock" : "lock")}>{s.locked ? "בטל נעילה" : "נעל"}</button>
          <button role="menuitem" disabled={s.locked} onClick={() => act("alternatives")}>צור חלופות</button>
          <button role="menuitem" disabled={s.locked || !engine || !!job} title={job ? "השוט כבר בעבודה" : engine ? "" : "בחר מנוע למעלה"} onClick={() => act("render", { engine })}>
            {job ? (job.status === "running" ? "ברינדור…" : "בתור…") : `שלח לעיבוד (${engine || "בחר מנוע"})`}
          </button>
          <button role="menuitem" onClick={() => { setTakes(true); setMenu(false); }}>החלף תוצאה / טייקים</button>
        </div>
      )}
      {thumb ? <img className="thumb" src={thumb} alt={`תמונה לשוט ${s.id}`} /> : <div className="thumb" />}
      {sel && (
        <div className="muted" style={{ fontSize: 11 }} title={`${ORIGIN_HE[sel.origin] || sel.origin}${s.selection_reason ? " · " + s.selection_reason : ""}`}>
          ✓ טייק נבחר{sel.origin === "demo" ? " (דמו)" : ""} ⓘ
        </div>
      )}
      <div style={{ marginTop: 6 }}>{s.action}</div>
      <MotionPick doc={doc} s={s} upd={upd} />
      <div className="muted ltr" style={{ fontSize: 12 }}>
        {s.frame_size} · {s.angle} · {s.camera_move} · {s.lighting}
      </div>
      <CameraDiagram frame={s.frame_size} angle={s.angle} move={s.camera_move} aspect={doc.brief?.aspect} small />
      <div className="row" style={{ marginTop: 4 }}>
        <SourceTag source={s.source} />
        <span className="muted">טייקים: {(s.takes || []).length}</span>
      </div>
      {edit && (
        <div className="col" style={{ marginTop: 8 }}>
          <div className="field"><label>משך (ש׳)</label><Editable type="number" value={s.duration} disabled={s.locked} onSave={(v) => upd({ duration: Number(v) })} label="משך" /></div>
          <div className="field"><label>גודל פריים</label><Select value={s.frame_size} options={FRAME} disabled={s.locked} onChange={(v) => upd({ frame_size: v })} /></div>
          <div className="field"><label>זווית</label><Select value={s.angle} options={ANGLE} disabled={s.locked} onChange={(v) => upd({ angle: v })} /></div>
          <div className="field"><label>תנועת מצלמה</label><Select value={s.camera_move} options={MOVE} disabled={s.locked} onChange={(v) => upd({ camera_move: v })} /></div>
          <div className="field"><label>תאורה</label><Select value={s.lighting} options={LIGHT} disabled={s.locked} onChange={(v) => upd({ lighting: v })} /></div>
          <div className="field"><label>קומפוזיציה</label><Editable value={s.composition} disabled={s.locked} dir="ltr" onSave={(v) => upd({ composition: v })} /></div>
          <div className="field"><label>פעולה (עברית)</label><Editable value={s.action} disabled={s.locked} onSave={(v) => upd({ action: v })} /></div>
          <div className="field"><label>Action (EN, לפרומפט)</label><Editable value={s.action_en} dir="ltr" disabled={s.locked} onSave={(v) => upd({ action_en: v })} /></div>
          <div className="field"><label>אודיו</label><Editable value={s.audio} disabled={s.locked} onSave={(v) => upd({ audio: v })} /></div>
          <div className="field"><label>הערות</label><Editable value={s.notes} multiline disabled={s.locked} onSave={(v) => upd({ notes: v })} /></div>
          <div className="field">
            <label>תמונת פתיחה</label>
            <Select
              value={s.start_frame || ""}
              disabled={s.locked}
              options={[{ v: "", l: "— ללא —" }, ...doc.assets.filter((a: any) => a.type === "image").map((a: any) => ({ v: a.id, l: a.filename }))]}
              onChange={(v) => upd({ start_frame: v || null })}
            />
          </div>
          <div className="field">
            <label>עדיפות</label>
            <Select value={String(s.priority ?? 5)} options={["1", "2", "3", "4", "5", "6", "7", "8", "9"]} disabled={s.locked} onChange={(v) => upd({ priority: Number(v) })} />
          </div>
          {s.alternatives?.length > 0 && (
            <div className="note">
              <b>חלופות אחרונות:</b>
              {s.alternatives[s.alternatives.length - 1].variants.map((v: any, i: number) => (
                <div key={i} className="ltr mono" style={{ fontSize: 11 }}>
                  [{v.name}] {v.text}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
      {takes && <TakesModal pid={pid} doc={doc} shot={s} reload={reload} onClose={() => setTakes(false)} />}
    </div>
  );
}

export function TimelineBar({ doc, pid }: { doc: any; pid: string }) {
  const total = Math.max(doc.planned_duration || 0, 0.1);
  const W = 1000;
  return (
    <div className="tl" aria-label="ציר זמן שוטים">
      <div className="ruler" style={{ width: W }}>
        {Array.from({ length: Math.floor(total) + 1 }, (_, i) => i)
          .filter((i) => i % Math.max(1, Math.round(total / 20)) === 0)
          .map((i) => (
            <span key={i} style={{ left: (i / total) * W }}>
              {i}s
            </span>
          ))}
      </div>
      <div className="track" style={{ width: W }}>
        {doc.shots.map((s: any) => (
          <div key={s.id} className={`clip ${s.locked ? "locked" : ""}`} style={{ left: (s.start / total) * W, width: Math.max(2, (s.duration / total) * W - 1) }} title={`${s.id} ${s.start}–${s.end}`}>
            {s.id}
          </div>
        ))}
      </div>
    </div>
  );
}

export default function BoardTab({ pid, doc, reload }: TabProps) {
  const [view, setView] = useState<"cards" | "timeline">("cards");
  const { busy, refresh } = useRendering(pid, reload);
  const stale = useStale(pid, doc);
  const [engine, setEngine] = useState("");
  const move = async (i: number, d: number) => {
    const order = doc.shots.map((s: any) => s.id);
    const j = i + d;
    if (j < 0 || j >= order.length) return;
    [order[i], order[j]] = [order[j], order[i]];
    await run(api.post(`/api/projects/${pid}/shots/reorder`, { order }));
    reload();
  };
  const tr = doc._timing;
  return (
    <div className="col">
      <div className="row">
        <button className={view === "cards" ? "primary" : ""} onClick={() => setView("cards")}>כרטיסים</button>
        <button className={view === "timeline" ? "primary" : ""} onClick={() => setView("timeline")}>ציר זמן</button>
        <span className="muted">
          סה״כ {tr.total} ש׳ {tr.target ? `(יעד ${tr.target})` : ""} · {tr.issues.length ? `${tr.issues.length} פערים/חפיפות` : "ללא פערים או חפיפות"}
        </span>
        <span className="spacer" />
        <label className="row">
          מנוע לשליחה לעיבוד:
          <Select value={engine} label="מנוע" options={[{ v: "", l: "— בחר —" }, { v: "demo", l: "דמו (סינתטי)" }, { v: "footage", l: "חומר שהועלה" }, { v: "comfyui", l: "ComfyUI" }, { v: "ltx", l: "LTX-2.3 (וידאו + סאונד)" }, { v: "h3", l: "MiniMax H3 (וידאו + סאונד)" }, { v: "mlx", l: "MLX (סטילס)" }]} onChange={setEngine} />
        </label>
        <button onClick={async () => { await run(api.post(`/api/projects/${pid}/items/shots`, { duration: 3 })); reload(); }}>הוסף שוט</button>
        <a href={`/api/projects/${pid}/export/storyboard.html`} target="_blank" rel="noreferrer"><button>תצוגת סטוריבורד להדפסה</button></a>
      </div>
      {doc.shots.length === 0 && <Empty>אין שוטים. כתוב למפיק: ״תכנן קליפ של 20 שניות ב־16:9״.</Empty>}
      <TimelineBar doc={doc} pid={pid} />
      <StaleNote stale={stale} doc={doc} />
      {view === "cards" ? (
        <div className="cards">
          {doc.shots.map((s: any) => (
            <ShotCard key={s.id} pid={pid} doc={doc} s={s} reload={reload} engine={engine} job={busy[s.id]} refresh={refresh} stale={stale[s.id]} />
          ))}
        </div>
      ) : (
        <table>
          <thead>
            <tr><th>שוט</th><th>התחלה</th><th>סוף</th><th>משך</th><th>פריים</th><th>זווית</th><th>תנועה</th><th>סטטוס</th><th>סדר</th></tr>
          </thead>
          <tbody>
            {doc.shots.map((s: any, i: number) => (
              <tr key={s.id}>
                <td>{s.id} {s.locked && "🔒"}</td>
                <td>{fmt(s.start)}</td>
                <td>{fmt(s.end)}</td>
                <td>{s.duration}</td>
                <td className="ltr">{s.frame_size}</td>
                <td className="ltr">{s.angle}</td>
                <td className="ltr">{s.camera_move}</td>
                <td><Badge s={s.status} /></td>
                <td className="row small">
                  <button aria-label="הזז מוקדם" disabled={i === 0 || s.locked} onClick={() => move(i, -1)}>▲</button>
                  <button aria-label="הזז מאוחר" disabled={i === doc.shots.length - 1 || s.locked} onClick={() => move(i, 1)}>▼</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
