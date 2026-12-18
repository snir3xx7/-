import React, { useEffect, useState } from "react";
import { api, fileUrl, ORIGIN_HE } from "../api";
import type { TabProps } from "../pages/Project";
import CameraDiagram from "../CameraDiagram";
import { Editable, Empty, Modal, run, Select, toast, usePoll } from "../ui";

const SECTIONS: [string, string, string][] = [
  ["character", "דמויות", "איך כל דמות נראית: גיל, מבנה, שיער, לבוש, צבעים"],
  ["location", "לוקיישנים", "איפה זה קורה: המקום, שעת היום, האווירה"],
  ["prop", "אביזרים", "חפצים חשובים שחוזרים בסרט"],
  ["frame", "פריים לכל שוט", "איך ייראה כל שוט, עם תרשים מצלמה. פריים מאושר נהיה תמונת הפתיחה של השוט"],
];
const ACTIVE = ["queued", "running", "held", "blocked"];

function AddItem({ pid, kind, reload }: { pid: string; kind: string; reload: () => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [en, setEn] = useState("");
  if (!open) return <button className="small" onClick={() => setOpen(true)}>+ הוסף</button>;
  return (
    <div className="panel col" style={{ maxWidth: 520 }}>
      <div className="field"><label>שם</label><input value={name} onChange={(e) => setName(e.target.value)} /></div>
      <div className="field"><label>תיאור (עברית)</label><textarea value={desc} onChange={(e) => setDesc(e.target.value)} rows={2} /></div>
      <div className="field"><label>תיאור באנגלית למודל התמונה (רצוי)</label><textarea dir="ltr" value={en} onChange={(e) => setEn(e.target.value)} rows={2} /></div>
      <div className="row">
        <button className="primary" disabled={!name.trim()} onClick={async () => {
          const r = await run(api.post(`/api/projects/${pid}/lookbook/items`, { kind, name, description: desc, prompt_en: en }), "נוסף");
          if (r) { setOpen(false); setName(""); setDesc(""); setEn(""); reload(); }
        }}>שמור</button>
        <button onClick={() => setOpen(false)}>ביטול</button>
      </div>
    </div>
  );
}

function LookCard({ pid, doc, it, job, reload, gen, engineOk }: any) {
  const [zoom, setZoom] = useState(false);
  const assets = doc.assets || [];
  const sel = assets.find((a: any) => a.id === it.selected);
  const img = (it.images || []).find((x: any) => x.asset_id === it.selected);
  const shot = it.kind === "frame" ? doc.shots.find((s: any) => s.id === it.ref) : null;
  const patch = async (b: any, ok?: string) => {
    const r: any = await run(api.patch(`/api/projects/${pid}/lookbook/${it.id}`, b), ok);
    if (r?.note) toast(r.note);
    reload();
  };
  const busy = job && ACTIVE.includes(job.status);
  return (
    <div className={`panel ${it.approved ? "approved" : ""}`} data-look={it.kind}>
      <div className="row">
        <b className="grow">{it.name}</b>
        {it.approved && <span className="badge b-approved">{it.approved_auto ? "אושר אוטומטית" : "אושר"}</span>}
        {img && <span className={`badge ${img.origin === "demo" ? "b-demo" : ""}`}>{ORIGIN_HE[img.origin] || img.origin}</span>}
      </div>
      {sel ? (
        <img className="look-img" src={fileUrl(pid, sel.path)} alt={`${it.name}`} onClick={() => setZoom(true)} />
      ) : (
        <div className="look-empty">{busy ? (job.status === "running" ? "מייצר תמונה…" : "בתור ליצירה") : "אין תמונה עדיין"}</div>
      )}
      {(it.images || []).length > 1 && (
        <div className="look-vers" aria-label="גרסאות">
          {it.images.map((im: any) => {
            const a = assets.find((x: any) => x.id === im.asset_id);
            return a ? <img key={im.asset_id} className={im.asset_id === it.selected ? "on" : ""} src={fileUrl(pid, a.thumb || a.path)}
              alt="גרסה" title={`seed ${im.seed}${im.identity?.checked ? ` · זהות ${im.identity.min}/10` : ""}${im.attempt > 1 ? ` · ניסיון ${im.attempt}` : ""}`} onClick={() => patch({ asset_id: im.asset_id }, "הגרסה נבחרה")} /> : null;
          })}
        </div>
      )}
      {img?.settings?.refs?.length > 0 && (
        <div className="look-refs" data-refs={img.settings.refs.length}>
          <span className="muted" style={{ fontSize: 12 }}>נוצר מתוך:</span>
          {img.settings.refs.map((r: any, k: number) => {
            const a = assets.find((x: any) => x.id === r.asset_id);
            return a ? <img key={k} src={fileUrl(pid, a.thumb || a.path)} alt={r.name} title={`תמונה ${k + 1}: ${r.name}${r.approved ? "" : " (עוד לא אושרה)"}`} /> : null;
          })}
        </div>
      )}
      {img?.settings?.refs_missing?.length > 0 && (
        <div className="note">בלי תמונת רפרנס ל: {img.settings.refs_missing.join(", ")} — ייתכן שייראו אחרת בשוטים שונים</div>
      )}
      {img?.identity && it.kind === "frame" && <IdentityBadge idn={img.identity} />}
      {job?.status === "failed" && <div className="note" style={{ color: "#ff8080" }}>היצירה נכשלה: {job.error}</div>}
      {shot && (
        <div style={{ marginTop: 6 }}>
          <CameraDiagram frame={shot.frame_size} angle={shot.angle} move={shot.camera_move} aspect={doc.brief?.aspect} />
          <div className="muted" style={{ fontSize: 12 }}>{shot.duration} ש׳ · {shot.lighting}</div>
        </div>
      )}
      <div className="field"><label>תיאור</label><Editable value={it.description} multiline disabled={it.approved} onSave={(v) => patch({ description: v })} label="תיאור" /></div>
      <div className="field">
        <label>{it.kind === "frame" ? "פרומפט לפריים (ריק = לפי מפרט השוט)" : "תיאור באנגלית למודל התמונה"}</label>
        <Editable value={it.prompt_en} multiline dir="ltr" disabled={it.approved} onSave={(v) => patch({ prompt_en: v })} label="prompt" />
      </div>
      {it.kind !== "frame" && it.shots?.length > 0 && <div className="muted" style={{ fontSize: 12 }}>מופיע בשוטים: {it.shots.join(", ")}</div>}
      <div className="row" style={{ marginTop: 6, flexWrap: "wrap" }}>
        <button disabled={busy || !engineOk} title={engineOk ? "" : "בחר מנוע תמונה למעלה"} onClick={() => gen([it.id], (it.images || []).length > 0)}>
          {(it.images || []).length ? "גרסה נוספת" : "צור תמונה"}
        </button>
        {it.selected && (
          <button className={it.approved ? "" : "primary"} onClick={() => patch({ approved: !it.approved }, it.approved ? "האישור בוטל" : "אושר")}>
            {it.approved ? "בטל אישור" : it.kind === "frame" ? "אשר כתמונת פתיחה לשוט" : "אשר את המראה"}
          </button>
        )}
        {!it.ref && (
          <button className="small" onClick={async () => {
            if (!confirm(`להסיר את הכרטיס «${it.name}»? התמונות נשארות בטאב מדיה.`)) return;
            await run(api.post(`/api/projects/${pid}/lookbook/${it.id}/delete`, { confirm: true }), "הוסר");
            reload();
          }}>הסר</button>
        )}
      </div>
      {zoom && sel && (
        <Modal title={it.name} onClose={() => setZoom(false)} wide>
          <img src={fileUrl(pid, sel.path)} alt={it.name} style={{ width: "100%" }} />
          {img && <div className="muted ltr mono" style={{ fontSize: 11 }}>{img.engine} · seed {img.seed} · {img.prompt}</div>}
        </Modal>
      )}
    </div>
  );
}

export function IdentityBadge({ idn, min = 7 }: { idn: any; min?: number }) {
  if (!idn?.checked) return idn?.why ? <div className="muted" style={{ fontSize: 12 }} data-identity="unchecked">זהות: {idn.why}</div> : null;
  return (
    <div className="row" style={{ flexWrap: "wrap", gap: 4 }} data-identity={idn.min}>
      {idn.per.map((p: any) => (
        <span key={p.name} className={`badge ${p.score >= min ? "b-approved" : "b-failed"}`} title={p.differences_he || ""}>
          {p.name}: {p.score}/10 {p.score >= min ? "זהה" : "שונה"}
        </span>
      ))}
    </div>
  );
}

const ENGINE_TEXT: Record<string, { title: string; intro: string; next: string }> = {
  image: {
    title: "מנוע ״דמויות זהות״ — אותו פרצוף, שיער ובגדים בכל שוט",
    intro: "מנוע שמקבל את התמונה המאושרת של הדמות ומצייר ממנה כל פריים, במקום לנחש מחדש מהתיאור.",
    next: "צור תמונה לכל דמות, אשר, ואז צור את הפריימים.",
  },
  video: {
    title: "מנוע ״מפריים לווידאו״ — כל שוט מתחיל מהפריים המאושר",
    intro: "מנוע וידאו שמקבל את הפריים המאושר של השוט ומניע אותו, כך שהדמויות בסרטון הן אותן דמויות מהפריימים.",
    next: "אשר פריים לכל שוט, ואז ״הפק״ — הוא נבחר אוטומטית כמנוע הווידאו.",
  },
};

function CharacterEngines({ onAdded, kind = "image" }: { onAdded: () => void; kind?: "image" | "video" }) {
  const T = ENGINE_TEXT[kind];
  const [list, setList] = useState<any[] | null>(null);
  const [warn, setWarn] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  const load = () => api.get("/api/workflows/builtin").then((r) => { setList(r.builtin.filter((b: any) => (b.kind || "image") === kind)); setWarn(r.warnings || []); }).catch(() => setList([]));
  useEffect(() => { api.get("/api/workflows/builtin").then((r) => setWarn(r.warnings || [])).catch(() => {}); }, []);
  useEffect(() => { if (open && !list) load(); }, [open]);
  return (
    <div className="panel" data-builtin={kind}>
      <div className="row">
        <b className="grow">{T.title}</b>
        <button className="small" onClick={() => setOpen(!open)}>{open ? "סגור" : "פרטים והוספה"}</button>
      </div>
      {kind === "image" && warn.map((w) => <div key={w} className="note" data-comfy-warning style={{ color: "#ffb3b3" }}>⚠ {w}</div>)}
      {open && (
        <div className="col" style={{ marginTop: 6 }}>
          <p className="muted" style={{ margin: 0 }}>
            {T.intro} הוא רץ ב־ComfyUI על המק שלך.
            הקבצים לא יורדים מכאן: קודם מריצים את <span className="mono">{kind === "video" ? "Install-Video.command" : "Install-Characters.command"}</span> שבתיקיית האפליקציה.
            הוא מציג מקור, גודל ויעד לכל קובץ ושואל לפני כל הורדה. אחרי ההתקנה לוחצים כאן ״הוסף לאולפן״. אחר כך: {T.next}
          </p>
          {!list && <div className="muted">טוען…</div>}
          {list?.map((b) => (
            <div key={b.key} className="panel" data-builtin-key={b.key}>
              <div className="row" style={{ flexWrap: "wrap" }}>
                <b className="grow">{b.name}</b>
                <span className={`badge ${b.commercial ? "b-approved" : "b-failed"}`}>{b.commercial ? "מסחרי מותר" : "לא מסחרי"}</span>
              </div>
              <div className="muted" style={{ fontSize: 12 }}>רישיון: {b.license_he}</div>
              <div className="muted" style={{ fontSize: 12 }}>{kind === "video" ? (b.key === "wan22_animate" ? "פריים מאושר + סרטון תנועה לשוט (בלוח השוטים)" : "מתחיל מהפריים המאושר") : `עד ${b.slots} תמונות רפרנס בכל פריים`} · {b.speed_he} · הורדה של כ־{b.total_gb}GB</div>
              <details>
                <summary className="muted" style={{ fontSize: 12 }}>קבצים ({b.models.length}{b.custom_nodes.length ? " + תוסף ComfyUI" : ""})</summary>
                <ul className="ltr mono" style={{ fontSize: 11 }}>
                  {b.models.map((m: any) => <li key={m.file}>models/{m.folder}/{m.file} — {(m.size / 1e9).toFixed(2)}GB</li>)}
                  {b.custom_nodes.map((n: any) => <li key={n.name}>custom_nodes/{n.name} @ {n.commit.slice(0, 7)} (+ pip {n.pip})</li>)}
                </ul>
              </details>
              <div className="row" style={{ marginTop: 4, flexWrap: "wrap" }}>
                {b.workflow_id ? (
                  b.status?.ok ? <span className="badge b-approved">מחובר ומוכן</span>
                    : <span className="note" style={{ margin: 0 }}>
                        נוסף לאולפן, אבל ComfyUI {b.status?.kind === "unreachable" || b.status?.error ? "לא זמין כרגע" : "עוד לא מוצא את כל הקבצים"}
                        {b.status?.missing_models?.length ? ` (חסרים ${b.status.missing_models.length} קבצים — הרץ את ${b.installer})` : ""}
                        {b.status?.missing_nodes?.length ? ` (חסר צומת ב־ComfyUI: ${b.status.missing_nodes.map((n: any) => n.class_type).join(", ")} — הרץ את ${b.installer} והפעל מחדש)` : ""}
                      </span>
                ) : (
                  <button className="primary" onClick={async () => {
                    const r = await run(api.post(`/api/workflows/builtin/${b.key}`, {}), "נוסף לאולפן");
                    if (r) { setList(null); load(); onAdded(); }
                  }}>הוסף לאולפן</button>
                )}
                {b.workflow_id && <button className="small" onClick={() => { setList(null); load(); }}>בדוק שוב</button>}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Compare({ pid, doc, gen, engineOk, tick }: any) {
  const [data, setData] = useState<any>(null);
  useEffect(() => { api.get(`/api/projects/${pid}/lookbook/compare`).then(setData).catch(() => setData(null)); }, [pid, tick]);
  if (!data) return null;
  const chars = data.characters.filter((c: any) => c.frames.length);
  if (!chars.length) return null;
  const assets = doc.assets || [];
  const src = (id?: string) => { const a = assets.find((x: any) => x.id === id); return a ? fileUrl(pid, a.thumb || a.path) : null; };
  return (
    <section className="col" data-compare>
      <h3 style={{ margin: 0 }}>השוואת דמויות — האם זו אותה דמות בכל שוט?</h3>
      <div className="muted" style={{ fontSize: 12 }}>
        מימין התמונה המאושרת של הדמות, ולידה כל פריים שהיא מופיעה בו.
        {data.vision ? ` הציון (0–10) נותן המודל המקומי, שמשווה את שתי התמונות. מתחת ל־${data.min_identity} הפריים נוצר שוב אוטומטית (עד 3 ניסיונות), והגרסה הכי דומה נבחרת.` : ` ${data.vision_why}.`}
      </div>
      {chars.map((c: any) => {
        const weak = c.frames.filter((f: any) => f.score != null && f.score < data.min_identity);
        return (
          <div key={c.item_id} className="panel" data-compare-char={c.name}>
            <div className="row" style={{ alignItems: "flex-start", flexWrap: "wrap", gap: 10 }}>
              <div className="cmp-cell cmp-ref">
                {src(c.asset_id) ? <img src={src(c.asset_id)!} alt={c.name} /> : <div className="look-empty">אין תמונה</div>}
                <b>{c.name}</b>
                <span className={`badge ${c.approved ? "b-approved" : ""}`}>{c.approved ? "מאושר — זה הרפרנס" : "עוד לא אושר"}</span>
              </div>
              {c.frames.map((f: any) => (
                <div key={f.frame_id} className="cmp-cell">
                  {src(f.asset_id) ? <img src={src(f.asset_id)!} alt={f.name} /> : <div className="look-empty">אין פריים</div>}
                  <span>{f.shot_id}</span>
                  {f.score != null
                    ? <span className={`badge ${f.score >= data.min_identity ? "b-approved" : "b-failed"}`} title={f.differences_he}>{f.score}/10</span>
                    : <span className="muted" style={{ fontSize: 11 }}>{f.why || "לא נבדק"}</span>}
                  {!f.used_ref && f.asset_id && <span className="muted" style={{ fontSize: 11 }}>נוצר בלי התמונה של הדמות</span>}
                </div>
              ))}
            </div>
            {!c.approved && <div className="note">אשר קודם את התמונה של {c.name} (בכרטיס הדמות), ואז צור את הפריימים, כדי שכולם ייצאו מאותה תמונה.</div>}
            <div className="row" style={{ marginTop: 6, flexWrap: "wrap" }}>
              {weak.length > 0 && (
                <button className="primary" disabled={!engineOk} onClick={() => gen(weak.map((f: any) => f.frame_id), true)}>
                  צור מחדש {weak.length} פריימים שלא תואמים
                </button>
              )}
              <button disabled={!engineOk || !c.approved} onClick={() => gen(c.frames.filter((f: any) => !f.used_ref).map((f: any) => f.frame_id), true)}>
                צור מחדש פריימים שנוצרו בלי התמונה שלה ({c.frames.filter((f: any) => !f.used_ref).length})
              </button>
            </div>
          </div>
        );
      })}
    </section>
  );
}

export default function LookTab({ pid, doc, reload }: TabProps) {
  const items: any[] = doc.lookbook || [];
  const [engines, setEngines] = useState<any[]>([]);
  const [eng, setEng] = useState("");
  const [useLlm, setUseLlm] = useState(true);
  const [msg, setMsg] = useState("");
  const [engTick, setEngTick] = useState(0);
  useEffect(() => {
    api.get("/api/lookbook/engines").then((r) => {
      setEngines(r.engines);
      const real = r.engines.find((e: any) => e.id !== "demo");
      setEng((x) => (x && !x.startsWith("demo") ? x : real ? `${real.id}|${real.workflow_id || ""}` : x));
    });
  }, [engTick]);
  const [jobs, reloadJobs] = usePoll(() => api.get(`/api/jobs?project_id=${pid}`), 2000, [pid]);
  const lj = (jobs?.jobs || []).filter((j: any) => j.type === "look_image");
  const done = lj.filter((j: any) => j.status === "succeeded").length;
  useEffect(() => { if (done) reload(); }, [done]);
  const jobFor = (id: string) => lj.filter((j: any) => j.params?.item_id === id).sort((a: any, b: any) => b.created - a.created)[0];
  const running = lj.filter((j: any) => ACTIVE.includes(j.status)).length;
  const [eid, wid] = eng.split("|");
  const gen = async (ids: string[] | null, again = false) => {
    const r: any = await run(api.post(`/api/projects/${pid}/lookbook/generate`, { engine: eid, workflow_id: wid || null, item_ids: ids, again }));
    if (r) {
      setMsg(r.job_ids.length ? `${r.job_ids.length} תמונות נכנסו לתור (${r.engine.label})` : "לכל הכרטיסים כבר יש תמונה");
      reloadJobs();
      reload();
    }
  };
  const sync = async () => {
    setMsg("מעדכן…");
    const r: any = await run(api.post(`/api/projects/${pid}/lookbook/sync`, { llm: useLlm }));
    setMsg(r ? (r.source === "llm" ? "המודל המקומי: " : "לפי התוכנית: ") + r.he : "");
    reload();
  };
  const missing = items.filter((i) => !(i.images || []).length).length;
  const engOpts = [{ v: "", l: "— בחר מנוע תמונה —" }, ...engines.map((e) => ({ v: `${e.id}|${e.workflow_id || ""}`, l: e.label }))];
  const onlyDemo = engines.length > 0 && engines.every((e) => e.id === "demo");
  return (
    <div className="col">
      <div className="panel">
        <h3>לוק ויזואלי — לראות את הסרט לפני שמצלמים</h3>
        <p className="muted">
          תמונה לכל דמות, לוקיישן ואביזר, ופריים לכל שוט עם תרשים שמראה איפה המצלמה עומדת. התמונות נוצרות רק במנוע תמונות
          שחיברת (MLX או workflow תמונה ב־ComfyUI). מנוע הדמו מצייר כרטיס מסומן DEMO, לא תמונה של מודל.
          בהפקה אוטומטית זה קורה לבד לפני הצילום.
        </p>
        {onlyDemo && <div className="note">אין מנוע תמונות מחובר. במסך ״חיבורים״ בחר פקודת MLX (למשל mflux) או ייבא workflow של תמונה ל־ComfyUI.</div>}
        <div className="row" style={{ flexWrap: "wrap" }}>
          <label className="row">מנוע: <Select value={eng} label="מנוע תמונה" options={engOpts} onChange={setEng} /></label>
          <button className="primary" disabled={!eid || !items.length} onClick={() => gen(null)}>
            צור את כל התמונות החסרות ({missing})
          </button>
          <label className="row"><input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} /> מודל מקומי מזהה דמויות, לוקיישנים ואביזרים</label>
          <button onClick={sync}>עדכן כרטיסים מהתוכנית</button>
          {running > 0 && <span className="badge b-running">בעבודה: {running}</span>}
        </div>
        {msg && <div className="muted" style={{ marginTop: 4 }}>{msg}</div>}
      </div>
      <CharacterEngines onAdded={() => setEngTick((t) => t + 1)} />
      <CharacterEngines kind="video" onAdded={() => setEngTick((t) => t + 1)} />
      {(() => {
        const chars = items.filter((i) => i.kind === "character");
        const notOk = chars.filter((i) => !i.approved);
        const framesLeft = items.some((i) => i.kind === "frame" && !(i.images || []).length);
        return chars.length > 0 && notOk.length > 0 && framesLeft ? (
          <div className="note" data-approve-first>
            כדי שהדמויות ייראו זהות בכל שוט: צור תמונה לכל דמות, בחר את הגרסה הטובה ולחץ ״אשר את המראה״, ורק אחר כך צור את הפריימים.
            עוד לא אושרו: {notOk.map((i) => i.name).join(", ")}.
          </div>
        ) : null;
      })()}
      {!items.length && <Empty>אין עדיין כרטיסים. תכנן קליפ (כתוב למפיק ״תכנן קליפ של 20 שניות…״) ואז לחץ ״עדכן כרטיסים מהתוכנית״.</Empty>}
      {SECTIONS.map(([kind, title, hint]) => {
        const list = items.filter((i) => i.kind === kind);
        if (!list.length && kind === "frame") return null;
        return (
          <section key={kind} className="col">
            <div className="row">
              <h3 className="grow" style={{ margin: 0 }}>{title} <span className="muted" style={{ fontSize: 13 }}>({list.length})</span></h3>
              {kind !== "frame" && <AddItem pid={pid} kind={kind} reload={reload} />}
            </div>
            <div className="muted" style={{ fontSize: 12 }}>{hint}</div>
            {list.length ? (
              <div className="cards">
                {list.map((it) => <LookCard key={it.id} pid={pid} doc={doc} it={it} job={jobFor(it.id)} reload={reload} gen={gen} engineOk={!!eid} />)}
              </div>
            ) : <Empty>אין {title}.</Empty>}
          </section>
        );
      })}
      <Compare pid={pid} doc={doc} gen={gen} engineOk={!!eid} tick={`${done}|${doc.version || ""}|${items.filter((i) => i.approved).length}`} />
    </div>
  );
}
