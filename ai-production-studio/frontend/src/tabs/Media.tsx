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

const WEB_STATE_HE: Record<string, string> = {
  pending: "ממתין", sent: "נשלח", queued: "בתור", generating: "נוצר", needs_action: "דורש פעולה",
  failed: "נכשל", done: "הושלם", cancelled: "בוטל",
};
const WEB_KIND_HE: Record<string, string> = { t2i: "טקסט לתמונה", t2v: "טקסט לווידאו", i2v: "תמונה לווידאו" };
const EXPOSURE_HE: Record<string, string> = {
  public: "ציבורי כברירת מחדל", space_owner: "עובר לשרת של בעל ה־Space", unknown: "לא ידוע", none: "לא נשלח",
};

const CONN_HE: Record<string, string> = { mcp: "חיבור רשמי (MCP)", api: "API רשמי", browser: "גלישה אוטומטית", manual: "ידני: אתה יוצר, האולפן מייבא" };
const AUTO_HE: Record<string, string> = { allowed: "התנאים מתירים", forbidden: "התנאים אוסרים", blocked: "חסום לבוטים", unknown: "לא נבדק" };

function WebSites({ provs, onChange }: { provs: any[]; onChange: () => void }) {
  const blank = { name: "", url: "", kinds: ["t2v"], connection: "manual", automation: "unknown", terms_quote: "", exposure: "unknown", free: "" };
  const [f, setF] = useState<any>(blank);
  const [open, setOpen] = useState(false);
  const save = async () => {
    const r = await run(api.post("/api/web/providers", f), "האתר נוסף לסוכן");
    if (r) { setF(blank); setOpen(false); onChange(); }
  };
  const del = async (id: string) => { await run(api.del(`/api/web/providers/${id}`), "האתר הוסר"); onChange(); };
  const kind = (k: string, on: boolean) => setF({ ...f, kinds: on ? [...f.kinds, k] : f.kinds.filter((x: string) => x !== k) });
  return (
    <details>
      <summary>אתרים בסוכן ({provs.length})</summary>
      <table>
        <thead><tr><th>אתר</th><th>חיבור</th><th>אוטומציה לפי התנאים</th><th>חינם</th><th></th></tr></thead>
        <tbody>
          {provs.map((p) => (
            <tr key={p.id}>
              <td>{p.url ? <a href={p.url} target="_blank" rel="noreferrer">{p.name}</a> : p.name}</td>
              <td>{CONN_HE[p.connection] || p.connection}{p.mcp?.add && <div className="mono ltr small">{p.mcp.add}</div>}</td>
              <td title={p.terms_quote || ""}>{AUTO_HE[p.automation] || p.automation}</td>
              <td className="small">{p.free}</td>
              <td>{!p.builtin && <button onClick={() => del(p.id)}>הסר</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!open ? <button onClick={() => setOpen(true)}>➕ הוסף אתר</button> : (
        <div className="col">
          <div className="row">
            <input placeholder="שם האתר" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
            <input className="ltr" placeholder="https://..." value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />
          </div>
          <div className="row small">
            {(["t2i", "t2v", "i2v"] as const).map((k) => (
              <label key={k}><input type="checkbox" checked={f.kinds.includes(k)} onChange={(e) => kind(k, e.target.checked)} /> {WEB_KIND_HE[k]}</label>
            ))}
          </div>
          <div className="row">
            <Select label="חיבור" value={f.connection} options={Object.entries(CONN_HE).map(([v, l]) => ({ v, l }))} onChange={(v) => setF({ ...f, connection: v })} />
            <Select label="מה התנאים אומרים על אוטומציה" value={f.automation} options={Object.entries(AUTO_HE).map(([v, l]) => ({ v, l }))} onChange={(v) => setF({ ...f, automation: v })} />
            <Select label="חשיפת התוצרים" value={f.exposure} options={Object.entries(EXPOSURE_HE).map(([v, l]) => ({ v, l }))} onChange={(v) => setF({ ...f, exposure: v })} />
          </div>
          {f.connection === "browser" && (
            <textarea rows={2} placeholder="ציטוט מהתנאים של האתר שמתיר שימוש אוטומטי (חובה לגלישה אוטומטית)" value={f.terms_quote}
              onChange={(e) => setF({ ...f, terms_quote: e.target.value })} />
          )}
          <input placeholder="מה חינם (מכסה, רזולוציה, סימן מים)" value={f.free} onChange={(e) => setF({ ...f, free: e.target.value })} />
          <p className="muted small">לא בטוח מה התנאים אומרים? השאר "לא נבדק" ובקש מ־Claude Code: "בדוק את התנאים של האתר ועדכן אותו בסוכן האתרים".</p>
          <div className="row"><button className="primary" disabled={!f.name || !f.kinds.length} onClick={save}>שמור אתר</button><button onClick={() => setOpen(false)}>ביטול</button></div>
        </div>
      )}
    </details>
  );
}

function WebRequests({ pid, doc, reload }: TabProps) {
  const [provs, setProvs] = useState<any[] | null>(null);
  const [reqs, setReqs] = useState<any[]>([]);
  const [form, setForm] = useState<any>({ shot_id: doc.shots?.[0]?.id || "", provider: "zsky", kind: "t2v", prompt: "", input_asset: "", ok: false });
  const fileRef = useRef<HTMLInputElement>(null);
  const [target, setTarget] = useState<string>("");
  const load = async (fresh = false) => {
    if (!provs || fresh) setProvs((await api.get("/api/web/providers")).providers);
    setReqs((await api.get(`/api/projects/${pid}/web/requests`)).requests);
  };
  const prov = (provs || []).find((p) => p.id === form.provider);
  const images = doc.assets.filter((a: any) => a.type === "image");
  const needsOk = !!form.input_asset && prov && prov.exposure !== "none";
  const create = async () => {
    const r: any = await run(api.post(`/api/projects/${pid}/web/requests`, {
      shot_id: form.shot_id, provider: form.provider, kind: form.kind, prompt: form.prompt,
      input_asset: form.input_asset || null, confirm_exposure: form.ok,
    }));
    if (r) { await run(Promise.resolve(r), r.existing ? "כבר קיימת בקשה פתוחה זהה — לא נוצרה כפילות" : "הבקשה נשמרה"); load(); }
  };
  const setState = async (id: string, state: string) => { await run(api.patch(`/api/projects/${pid}/web/requests/${id}`, { state })); load(); };
  const upload = async (f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    const r = await run(fetch(`/api/projects/${pid}/web/requests/${target}/upload`, { method: "POST", body: fd, credentials: "same-origin" })
      .then(async (x) => { const j = await x.json(); if (!x.ok) throw new Error(j.error || x.status); return j; }), "הקובץ נכנס כטייק של השוט");
    if (r) { load(); reload(); }
  };
  return (
    <div className="panel">
      <h3>🌐 סוכן אתרים: יצירה באתרים חינמיים</h3>
      <p className="muted">האולפן שומר את הבקשה, את המזהה אצל האתר ואת הסטטוס. השליחה עצמה נעשית ב־Claude Code או בדפדפן, והקובץ חוזר לכאן כטייק של השוט הנכון.</p>
      {provs === null ? <button onClick={() => load()}>הצג בקשות ואתרים</button> : (
        <>
          <WebSites provs={provs} onChange={() => load(true)} />
          <div className="row">
            <Select label="שוט" value={form.shot_id} options={(doc.shots || []).map((s: any) => s.id)} onChange={(v) => setForm({ ...form, shot_id: v })} />
            <Select label="ספק" value={form.provider} options={provs.map((p) => ({ v: p.id, l: p.name }))} onChange={(v) => setForm({ ...form, provider: v, ok: false })} />
            <Select label="סוג" value={form.kind} options={(prov?.kinds || []).map((k: string) => ({ v: k, l: WEB_KIND_HE[k] || k }))} onChange={(v) => setForm({ ...form, kind: v })} />
            {form.kind === "i2v" && (
              <Select label="תמונה" value={form.input_asset} options={[{ v: "", l: "—" }, ...images.map((a: any) => ({ v: a.id, l: a.filename }))]} onChange={(v) => setForm({ ...form, input_asset: v, ok: false })} />
            )}
          </div>
          <textarea rows={2} value={form.prompt} placeholder="פרומפט" onChange={(e) => setForm({ ...form, prompt: e.target.value })} />
          {prov && (
            <div className="note small">
              <b>{prov.name}</b> · חינם: {prov.free} · חשיפה: {EXPOSURE_HE[prov.exposure] || prov.exposure}. {prov.exposure_note} · מה אומת: {prov.verified}
            </div>
          )}
          {needsOk && (
            <label className="row small"><input type="checkbox" checked={form.ok} onChange={(e) => setForm({ ...form, ok: e.target.checked })} />
              ראיתי לאן התמונה נשלחת ({prov.host}) ומה החשיפה שלה</label>
          )}
          <button className="primary" disabled={!form.shot_id || (needsOk && !form.ok)} onClick={create}>שמור בקשה</button>
          <input ref={fileRef} type="file" accept="video/*,image/*" style={{ display: "none" }}
            onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
          {reqs.length === 0 ? <Empty>אין בקשות.</Empty> : (
            <table>
              <thead><tr><th>שוט</th><th>ספק</th><th>סוג</th><th>מצב</th><th>מזהה באתר</th><th>הערה</th><th></th></tr></thead>
              <tbody>
                {reqs.map((r) => (
                  <tr key={r.id}>
                    <td>{r.shot_id}</td>
                    <td>{(provs.find((p) => p.id === r.provider) || {}).name || r.provider}</td>
                    <td>{WEB_KIND_HE[r.kind] || r.kind}</td>
                    <td><span className="badge">{WEB_STATE_HE[r.state] || r.state}</span>{r.error_kind && <span className="badge">{r.error_kind}</span>}</td>
                    <td className="mono ltr">{r.external_id || "—"}</td>
                    <td className="small">{r.advice?.text || r.note || ""}</td>
                    <td className="row small">
                      {!["done", "cancelled"].includes(r.state) && (
                        <>
                          <button onClick={() => { setTarget(r.id); fileRef.current?.click(); }}>ייבא קובץ</button>
                          <button onClick={() => setState(r.id, "cancelled")}>בטל</button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <button onClick={() => load(true)}>רענן</button>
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
      <WebRequests pid={pid} doc={doc} reload={reload} />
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
