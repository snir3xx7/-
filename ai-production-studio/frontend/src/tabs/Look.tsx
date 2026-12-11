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
              alt="גרסה" title={`seed ${im.seed}`} onClick={() => patch({ asset_id: im.asset_id }, "הגרסה נבחרה")} /> : null;
          })}
        </div>
      )}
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

export default function LookTab({ pid, doc, reload }: TabProps) {
  const items: any[] = doc.lookbook || [];
  const [engines, setEngines] = useState<any[]>([]);
  const [eng, setEng] = useState("");
  const [useLlm, setUseLlm] = useState(true);
  const [msg, setMsg] = useState("");
  useEffect(() => {
    api.get("/api/lookbook/engines").then((r) => {
      setEngines(r.engines);
      const real = r.engines.find((e: any) => e.id !== "demo");
      setEng((x) => x || (real ? `${real.id}|${real.workflow_id || ""}` : ""));
    });
  }, []);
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
    </div>
  );
}
