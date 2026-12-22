import React, { useRef, useState } from "react";
import { api, dataUrl, fileUrl, fmt, ORIGIN_HE } from "../api";
import { UploadZone } from "../Chat";
import type { TabProps } from "../pages/Project";
import { Empty, Modal, run, Select } from "../ui";
import { patchItem } from "./Docs";
import { shotThumb } from "./Board";

const MATCH: [string, string][] = [
  ["color", "צבע"],
  ["lighting", "תאורה"],
  ["angle", "זווית"],
  ["composition", "קומפוזיציה"],
  ["pace", "קצב"],
  ["character", "מראה דמות"],
];

export function RefsTab({ pid, doc, reload }: TabProps) {
  const [cmp, setCmp] = useState<any>(null);
  const assets = Object.fromEntries(doc.assets.map((a: any) => [a.id, a]));
  const upd = async (id: string, patch: any) => {
    await run(patchItem(pid, "references", id, patch));
    reload();
  };
  return (
    <div className="col">
      <UploadZone pid={pid} onDone={reload} />
      {doc.references.length === 0 && <Empty>אין רפרנסים. גרור תמונות למעלה ובחר את סוג הרפרנס.</Empty>}
      <div className="cards">
        {doc.references.map((r: any) => {
          const a = assets[r.asset_id];
          return (
            <div key={r.id} className="panel">
              <img className="thumb" src={fileUrl(pid, a?.thumb || a?.path)} alt={a?.filename} />
              <div className="row">
                <b className="grow">{a?.filename}</b>
                {a?.origin === "demo" && <span className="badge b-demo">דמו סינתטי</span>}
                <span className={`badge ${r.used_visually ? "b-active" : ""}`}>{r.used_visually ? "שימוש חזותי בפועל" : "תיאור טקסטואלי בלבד"}</span>
              </div>
              <div className="field">
                <label>סוג</label>
                <Select value={r.role} options={["object", "character", "lighting", "style", "location", "color", "composition", "motion"]} onChange={(v) => upd(r.id, { role: v })} />
              </div>
              <div className="field">
                <label>לדמות ב־</label>
                <div className="chips">
                  {MATCH.map(([k, l]) => (
                    <label key={k} className="chip">
                      <input type="checkbox" checked={!!r.match?.[k]} onChange={(e) => upd(r.id, { match: { ...r.match, [k]: e.target.checked } })} />
                      {l}
                    </label>
                  ))}
                </div>
              </div>
              <div className="field">
                <label>לא להעתיק</label>
                <input defaultValue={r.avoid} aria-label="מה לא להעתיק" onBlur={(e) => e.target.value !== r.avoid && upd(r.id, { avoid: e.target.value })} />
              </div>
              <div className="field">
                <label>שוטים</label>
                <div className="chips">
                  {doc.shots.map((s: any) => (
                    <label key={s.id} className="chip">
                      <input
                        type="checkbox"
                        checked={(r.shot_ids || []).includes(s.id)}
                        onChange={(e) => upd(r.id, { shot_ids: e.target.checked ? [...(r.shot_ids || []), s.id] : r.shot_ids.filter((x: string) => x !== s.id) })}
                      />
                      {s.id}
                    </label>
                  ))}
                </div>
              </div>
              <button onClick={async () => setCmp({ r, a, data: await api.post(`/api/projects/${pid}/references/${r.id}/compare`) })}>מקור מול תוצאה</button>
            </div>
          );
        })}
      </div>
      {cmp && (
        <Modal title="רפרנס מול תוצאה" wide onClose={() => setCmp(null)}>
          <div className="grid2">
            <div>
              <div className="muted">מקור</div>
              <img className="thumb" src={fileUrl(pid, cmp.a?.path)} alt="" />
              <div className="muted mono">
                {JSON.stringify(cmp.data.measured)}
              </div>
            </div>
            <div>
              <div className="muted">תוצאה (שוט מקושר ראשון)</div>
              {(() => {
                const s = doc.shots.find((x: any) => (cmp.r.shot_ids || []).includes(x.id));
                const t = s ? shotThumb(pid, doc, s) : "";
                return t ? <img className="thumb" src={t} alt="" /> : <Empty>אין עדיין תוצאה לשוט מקושר</Empty>;
              })()}
            </div>
          </div>
          <p>{cmp.data.usage_he}</p>
          <table>
            <thead>
              <tr><th>מאפיין ברפרנס</th><th>איך מיישמים</th><th>מה שונה בכוונה</th></tr>
            </thead>
            <tbody>
              {cmp.data.rows.length === 0 && (
                <tr><td colSpan={3} className="muted">לא סומן מאפיין לדמות. סמן ״לדמות ב־״ בכרטיס הרפרנס.</td></tr>
              )}
              {cmp.data.rows.map((x: any) => (
                <tr key={x.attribute}><td>{x.attribute}</td><td>{x.how}</td><td>{x.different}</td></tr>
              ))}
            </tbody>
          </table>
        </Modal>
      )}
    </div>
  );
}

function AnalysisView({ pid, doc, rep }: any) {
  const v = useRef<HTMLVideoElement>(null);
  const a = doc.assets.find((x: any) => x.id === rep.asset_id);
  const jump = (t: number) => {
    if (v.current) {
      v.current.currentTime = t;
      v.current.play();
    }
  };
  return (
    <div className="panel">
      <h3>דוח ניתוח · {a?.filename}</h3>
      <div className="note">מה נותח: {rep.what_was_analyzed_he}</div>
      <div className="grid2" style={{ marginTop: 8 }}>
        <video ref={v} src={fileUrl(pid, a?.path)} controls preload="metadata" />
        <div>
          <div className="mono ltr">
            {rep.meta.width}x{rep.meta.height} · {rep.meta.fps}fps · {fmt(rep.meta.duration)}s · {rep.meta.vcodec}
            {rep.meta.has_audio ? ` · audio ${rep.meta.acodec}` : " · no audio"}
          </div>
          <img className="thumb" src={dataUrl(rep.sheet)} alt="דף תמונות ממוזערות" style={{ marginTop: 6, aspectRatio: "auto" }} />
        </div>
      </div>
      <table style={{ marginTop: 8 }}>
        <thead>
          <tr><th>שוט</th><th>זמן</th><th>פריים</th><th>תצפית (נמדד)</th><th>פרשנות</th><th>המלצה</th></tr>
        </thead>
        <tbody>
          {rep.shots.map((s: any) => (
            <tr key={s.n}>
              <td>{s.n}</td>
              <td>
                <span dir="ltr"><button className="small" onClick={() => jump(s.start)}>▶ {fmt(s.start)}</button>–{fmt(s.end)}</span>
              </td>
              <td><img src={dataUrl(s.thumb)} style={{ width: 120 }} alt={`פריים שוט ${s.n}`} /></td>
              <td>{s.observations.join(" · ")}</td>
              <td>{s.interpretation.join(" · ") || "—"}</td>
              <td>{s.recommendations.join(" · ") || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {rep.audio?.present && (
        <div className="muted">
          אודיו: שיא {rep.audio.peak_dbfs} dBFS · שקטים: {(rep.audio.silences || []).map((x: any) => `${x.start}-${x.end}`).join(", ") || "אין"} · BPM משוער {rep.audio.bpm_estimate ?? "—"} (לא תומלל)
        </div>
      )}
      {rep.vision && <div className="note">מודל חזותי: {rep.vision}</div>}
    </div>
  );
}

function TurboImport({ pid, doc, reload }: TabProps) {
  const [items, setItems] = useState<any[] | null>(null);
  const [sel, setSel] = useState<string[]>([]);
  const imported = new Set(doc.assets.map((a: any) => a.meta?.source?.history_id).filter(Boolean));
  const load = async () => setItems((await api.get("/api/turbomlx/history")).items);
  const doImport = async () => {
    const r: any = await run(api.post(`/api/projects/${pid}/turbomlx/import`, { ids: sel }), "יובא מ־Turbo MLX");
    if (r) {
      setSel([]);
      reload();
    }
  };
  return (
    <div className="panel">
      <h3>ייבוא מ־Turbo MLX</h3>
      <p className="muted">קליפים שיצרת ידנית ב־Turbo MLX נכנסים לפרויקט כחומר וידאו (העתקה בלבד — המקור נשאר באפליקציה).</p>
      {items === null ? (
        <button onClick={load}>הצג היסטוריה</button>
      ) : items.length === 0 ? (
        <Empty>אין פריטים בהיסטוריה של Turbo MLX.</Empty>
      ) : (
        <>
          <div className="cards">
            {items.map((it) => (
              <label key={it.id} className="panel" style={{ opacity: imported.has(it.id) ? 0.5 : 1 }}>
                {it.poster && <img className="thumb" src={`/api/turbomlx/poster/${it.id}`} alt="" />}
                <div className="row">
                  <input type="checkbox" disabled={imported.has(it.id)} checked={sel.includes(it.id)}
                    onChange={(e) => setSel(e.target.checked ? [...sel, it.id] : sel.filter((x) => x !== it.id))} />
                  <b>{it.model}</b> {imported.has(it.id) && <span className="badge">כבר יובא</span>}
                </div>
                <div className="muted">{(it.prompt || "").slice(0, 140)}</div>
              </label>
            ))}
          </div>
          <button className="primary" disabled={!sel.length} onClick={doImport}>ייבא {sel.length || ""} לפרויקט</button>
        </>
      )}
    </div>
  );
}

export function MediaTab({ pid, doc, reload }: TabProps) {
  const reports = doc.analyses || [];
  return (
    <div className="col">
      <UploadZone pid={pid} onDone={reload} />
      <TurboImport pid={pid} doc={doc} reload={reload} />
      <div className="panel">
        <h3>כל הקבצים בפרויקט</h3>
        {doc.assets.length === 0 && <Empty>אין קבצים.</Empty>}
        <table>
          <thead>
            <tr><th></th><th>קובץ</th><th>סוג</th><th>מקור</th><th>פרטים</th><th></th></tr>
          </thead>
          <tbody>
            {doc.assets.map((a: any) => (
              <tr key={a.id}>
                <td>{(a.thumb || a.type === "image") && <img src={fileUrl(pid, a.thumb || a.path)} style={{ width: 80 }} alt="" />}</td>
                <td>{a.filename}</td>
                <td>{a.type}</td>
                <td><span className={`badge ${a.origin === "demo" ? "b-demo" : ""}`}>{ORIGIN_HE[a.origin] || a.origin}</span></td>
                <td className="mono ltr">
                  {a.meta?.width ? `${a.meta.width}x${a.meta.height} ` : ""}
                  {a.meta?.duration ? `${fmt(a.meta.duration)}s ` : ""}
                  {a.meta?.size ? `${(a.meta.size / 1e6).toFixed(1)}MB` : ""}
                </td>
                <td className="row small">
                  {a.type === "video" && (
                    <button onClick={async () => { await run(api.post(`/api/projects/${pid}/video/analyze`, { asset_id: a.id }), "ניתוח נכנס לתור"); }}>
                      נתח וידאו
                    </button>
                  )}
                  {a.type === "audio" && (
                    <button onClick={async () => { await run(api.post(`/api/projects/${pid}/music/analyze`, { asset_id: a.id }), "ניתוח נכנס לתור"); reload(); }}>
                      נתח כשיר
                    </button>
                  )}
                  <a href={fileUrl(pid, a.path)} target="_blank" rel="noreferrer"><button>פתח</button></a>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {reports.map((r: any) => (
        <AnalysisView key={r.asset_id} pid={pid} doc={doc} rep={r} />
      ))}
    </div>
  );
}
