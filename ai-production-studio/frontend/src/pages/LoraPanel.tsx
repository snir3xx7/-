import React, { useEffect, useState } from "react";
import { api } from "../api";
import { run, toast } from "../ui";

// LoRA library: files already on the computer, called by the words of the request.
const mb = (n: number) => (n >= 1024 ** 3 ? (n / 1024 ** 3).toFixed(1) + "GB" : Math.round(n / 1024 ** 2) + "MB");

// A link to a LoRA's page on Hugging Face or civitai (.com / .red): the studio finds the file, downloads it and checks it like a dragged file
export function LoraLink({ pid, onDone, onBusy }: { pid?: string; onDone?: (item?: any) => void; onBusy?: (b: boolean) => void }) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState("");
  const [choose, setChoose] = useState<any[] | null>(null);
  const [fam, setFam] = useState<any>(null);   // the model could not be found from the file: the user picks it
  const busyOn = (t: string) => { setBusy(t); onBusy?.(!!t); };
  const poll = async (jid: string) => {
    for (;;) {
      await new Promise((r) => setTimeout(r, 1500));
      const st: any = await api.get(`/api/loras/download/${jid}`).catch(() => null);
      if (!st) continue;
      if (st.status === "succeeded") {
        busyOn("");
        if (st.needs_family) {
          const fams = (await api.get("/api/loras")).families;
          setFam({ ...st, families: fams });
          return;
        }
        toast("🧩 " + (st.he || "ה־LoRA נוסף"));
        setUrl("");
        onDone?.(st.item);
        return;
      }
      if (st.status === "failed" || st.status === "cancelled") {
        busyOn("");
        toast(st.error || "ההורדה נכשלה", "err");
        return;
      }
      busyOn(st.size ? `מוריד… ${mb(st.done || 0)} מתוך ${mb(st.size)}` : "מוריד…");
    }
  };
  const go = async (path = "") => {
    setChoose(null);
    busyOn("מחפש את הקובץ בדף…");
    const r: any = await run(api.post("/api/loras/from-link", { url, pid: pid || "", path }));
    if (!r) return busyOn("");
    if (r.choose) { busyOn(""); setChoose(r.choose); return; }
    toast(r.he);
    busyOn("מוריד…");
    poll(r.job_id);
  };
  const finish = async (family: string) => {
    const r: any = await run(api.post("/api/loras/upload/finish", { tmp: fam.tmp, filename: fam.filename, family, pid: pid || "" }));
    if (r?.ok) { toast("🧩 " + r.he); setFam(null); setUrl(""); onDone?.(r.item); }
  };
  return (
    <div className="lora-link">
      <div className="row">
        <input className="grow" dir="ltr" value={url} disabled={!!busy} aria-label="קישור לדף LoRA"
          placeholder="🔗 קישור לדף LoRA ב־Hugging Face או civitai" onChange={(e) => setUrl(e.target.value)} />
        <button disabled={!!busy || !/(huggingface\.co|civitai\.(com|red))\//.test(url)} onClick={() => go()}>
          {busy ? <><span className="spinner" /> {busy}</> : "⬇️ הורד ובדוק"}
        </button>
      </div>
      {choose && (
        <div className="row small">
          <span className="muted">בדף יש כמה קבצים, איזה להוריד?</span>
          {choose.map((c) => <button key={c.path} onClick={() => go(c.path)} dir="ltr">{c.path} · {mb(c.size)}</button>)}
        </div>
      )}
      {fam && (
        <div className="row small">
          <span>{fam.filename}: לא זיהיתי לאיזה מודל הוא נועד. בחר:</span>
          {Object.entries(fam.families).map(([k, v]: any) => <button key={k} onClick={() => finish(k)}>{v}</button>)}
        </div>
      )}
    </div>
  );
}

// The user's own civitai key: for LoRAs whose creators let only signed-in users download. Never shown back.
function CivitaiKey() {
  const [st, setSt] = useState<any>(null);
  const [k, setK] = useState("");
  useEffect(() => { api.get("/api/loras/civitai-key").then(setSt).catch(() => {}); }, []);
  const save = async (key: string) => {
    const r: any = await run(api.post("/api/loras/civitai-key", { key }), key ? "המפתח נשמר" : "המפתח נמחק");
    if (r) { setSt(r); setK(""); }
  };
  if (!st) return null;
  return (
    <details className="lora-key">
      <summary>🔑 מפתח civitai {st.has_key ? <span className="muted">(שמור {st.key_hint})</span> : <span className="muted">(לא חובה)</span>}</summary>
      <p className="muted small-t">
        חלק מה־LoRA ב־civitai יורדים רק למי שמחובר. עם מפתח אישי הם יורדים ישר מהקישור. יוצרים אותו בחשבון civitai ←
        Account Settings ← API Keys. המפתח נשמר רק במחשב הזה, נשלח רק ל־civitai, ולא מוצג שוב.
      </p>
      <div className="row">
        <input className="grow" type="password" dir="ltr" autoComplete="off" value={k} aria-label="מפתח civitai"
          placeholder={st.has_key ? "מפתח חדש במקום השמור" : "הדבק כאן את המפתח"} onChange={(e) => setK(e.target.value)} />
        <button disabled={k.trim().length < 20} onClick={() => save(k.trim())}>שמור</button>
        {st.has_key && <button className="ghost" onClick={() => save("")}>מחק מפתח</button>}
      </div>
    </details>
  );
}

function LoraForm({ init, families, onSaved, onCancel }: any) {
  const [f, setF] = useState<any>({ strength: 0.8, trigger: "", note: "", always: false, ...init,
    keywords: Array.isArray(init.keywords) ? init.keywords.join(", ") : init.keywords || "" });
  const set = (k: string, v: any) => setF({ ...f, [k]: v });
  const save = async () => {
    const body = { name: f.name, family: f.family, keywords: f.keywords, trigger: f.trigger, strength: Number(f.strength), note: f.note, always: f.always, path: f.path };
    const r = init.id ? await run(api.patch(`/api/loras/${init.id}`, body), "נשמר") : await run(api.post("/api/loras", body), "נוסף לספרייה");
    if (r) onSaved();
  };
  return (
    <div className="panel lora-form">
      <div className="muted" dir="ltr" style={{ wordBreak: "break-all" }}>{f.path}</div>
      <div className="lora-grid">
        <label>שם<input value={f.name || ""} onChange={(e) => set("name", e.target.value)} /></label>
        <label>נועד למודל
          <select value={f.family || ""} onChange={(e) => set("family", e.target.value)}>
            <option value="">— בחר —</option>
            {Object.entries(families).map(([k, v]: any) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="wide">מילים שמפעילות אותו (מופרדות בפסיק)
          <input value={f.keywords} placeholder="למשל: אנימה, ציור יפני" onChange={(e) => set("keywords", e.target.value)} />
        </label>
        <label>מילת הפעלה לפרומפט (רשות)
          <input dir="ltr" value={f.trigger} placeholder="e.g. ghibli style" onChange={(e) => set("trigger", e.target.value)} />
        </label>
        <label>חוזק: {Number(f.strength).toFixed(2)}
          <input type="range" min={0.1} max={1.5} step={0.05} value={f.strength} onChange={(e) => set("strength", e.target.value)} />
        </label>
        <label className="wide">על מה הוא (עוזר למודל המקומי לבחור כשאין מילה מדויקת)
          <input value={f.note} onChange={(e) => set("note", e.target.value)} />
        </label>
        <label className="row wide"><input type="checkbox" checked={!!f.always} onChange={(e) => set("always", e.target.checked)} /> תמיד להפעיל (בכל הפקה, במנוע שמתאים לו)</label>
      </div>
      <div className="row">
        <button className="primary" disabled={!f.family} onClick={save}>{init.id ? "שמור" : "הוסף לספרייה"}</button>
        <button onClick={onCancel}>ביטול</button>
      </div>
    </div>
  );
}

export default function LoraPanel() {
  const [st, setSt] = useState<any>(null);
  const [files, setFiles] = useState<any[] | null>(null);
  const [form, setForm] = useState<any>(null);
  const [tryText, setTryText] = useState("");
  const [tryRes, setTryRes] = useState<any[] | null>(null);
  const [up, setUp] = useState<any>(null);      // a file whose model could not be found: the user picks it
  const [upBusy, setUpBusy] = useState(false);
  const upload = async (file?: File) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    setUpBusy(true);
    try {
      const r: any = await run(api.post("/api/loras/upload", fd));
      if (r?.ok) { toast("🧩 " + r.he); load(); }
      else if (r?.needs_family) setUp(r);
    } finally {
      setUpBusy(false);
    }
  };
  const finish = async (family: string) => {
    const r: any = await run(api.post("/api/loras/upload/finish", { tmp: up.tmp, filename: up.filename, family }));
    if (r?.ok) { toast("🧩 " + r.he); setUp(null); load(); }
  };
  const load = async () => setSt(await api.get("/api/loras"));
  useEffect(() => {
    load().catch(() => {});
  }, []);
  if (!st) return null;
  const scan = async () => {
    const r: any = await run(api.get("/api/loras/candidates"));
    if (r) setFiles(r.files);
  };
  const toggle = async (x: any) => {
    await run(api.patch(`/api/loras/${x.id}`, { enabled: !x.enabled }));
    load();
  };
  const remove = async (x: any) => {
    if (!confirm(`להוציא את «${x.name}» מהספרייה? הקובץ עצמו נשאר במחשב.`)) return;
    await run(api.post(`/api/loras/${x.id}/remove`));
    load();
  };
  const tryIt = async () => {
    const r: any = await run(api.post("/api/loras/try", { text: tryText }));
    if (r) setTryRes(r.chosen);
  };
  return (
    <div className="col">
      <div className="panel">
        <h3>🧩 ספריית LoRA</h3>
        <p className="muted">
          LoRA הוא קובץ קטן שמלמד את המנוע דמות, סגנון או מראה. מוסיפים כאן קבצים שכבר נמצאים במחשב, ונותנים לכל אחד מילים.
          כשתכתוב בקשה עם אחת המילים (למשל ״תפיק לי קליפ <b>אנימה</b>…״), הסוכן יפעיל אותו לבד. ״בלי לורה״ בבקשה — מכבה.
          כל מנוע מקבל רק LoRA שנועד למודל שלו.
        </p>
        {st.items.length === 0 && <div className="muted">הספרייה ריקה.</div>}
        {st.items.length > 0 && (
          <table className="lora-table">
            <thead><tr><th>שם</th><th>מודל</th><th>מילים</th><th>חוזק</th><th></th></tr></thead>
            <tbody>
              {st.items.map((x: any) => (
                <tr key={x.id} style={{ opacity: x.enabled ? 1 : 0.5 }}>
                  <td><b>{x.name}</b>{x.always && <span className="muted"> · תמיד</span>}{x.trigger && <div className="muted" dir="ltr">{x.trigger}</div>}</td>
                  <td>{st.families[x.family]}</td>
                  <td>{x.keywords.join(", ") || <span className="muted">—</span>}</td>
                  <td>{x.strength}</td>
                  <td className="row small">
                    <button onClick={() => setForm(x)}>ערוך</button>
                    <button onClick={() => toggle(x)}>{x.enabled ? "השבת" : "הפעל"}</button>
                    <button className="danger" onClick={() => remove(x)}>הוצא</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="row" style={{ marginTop: 10 }}>
          <label className={`button primary ${upBusy ? "disabled" : ""}`} style={{ cursor: "pointer" }}>
            {upBusy ? "מעלה ובודק…" : "⬆️ העלה קובץ LoRA"}
            <input type="file" accept=".safetensors" style={{ display: "none" }} disabled={upBusy}
                   onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
          <button onClick={scan}>➕ הוסף LoRA שכבר במחשב</button>
          <span className="muted small-t">בהעלאה האולפן קורא את הקובץ, מזהה לאיזה מודל הוא נועד ומה מילת ההפעלה, ומוסיף אותו לבד.</span>
        </div>
        <LoraLink onDone={load} />
        <CivitaiKey />
        {up && (
          <div className="panel">
            <b>{up.filename}</b>: לא זיהיתי לאיזה מודל הקובץ נועד. בחר:
            <div className="row">
              {Object.entries(st.families).map(([k, v]: any) => <button key={k} onClick={() => finish(k)}>{v}</button>)}
              <button className="ghost" onClick={() => setUp(null)}>ביטול</button>
            </div>
          </div>
        )}
        {form && <LoraForm key={form.id || form.path} init={form} families={st.families} onCancel={() => setForm(null)} onSaved={() => { setForm(null); setFiles(null); load(); }} />}
        {files && !form && (
          <div className="panel">
            <div className="muted">מחפש רק בתיקיות האלה: {st.roots.length ? st.roots.map((r: string) => <span key={r} dir="ltr" className="mono"> {r} </span>) : "אין — חבר את ComfyUI או אשר תיקייה בלשונית ״דיסק וקבצים״"}</div>
            {files.length === 0 && <div>לא נמצאו קובצי LoRA. שים את הקובץ בתיקיית ה־loras של ComfyUI, או בתיקייה שאישרת, ולחץ שוב.</div>}
            {files.map((c) => (
              <div key={c.path} className="row lora-cand">
                <span className="grow" dir="ltr">{c.name} <span className="muted">· {mb(c.size)}{c.family ? " · " + st.families[c.family] : ""}</span></span>
                {c.added ? <span className="muted">כבר בספרייה</span> : <button onClick={() => setForm({ path: c.path, name: c.name.replace(/\.safetensors$/i, ""), family: c.family })}>הוסף</button>}
              </div>
            ))}
          </div>
        )}
      </div>
      {st.items.length > 0 && (
        <div className="panel">
          <h4 style={{ marginTop: 0 }}>נסה: איזה LoRA ייבחר לבקשה?</h4>
          <div className="row">
            <input className="grow" value={tryText} placeholder="למשל: תפיק לי קליפ אנימה על חתול בגשם" onChange={(e) => setTryText(e.target.value)} />
            <button disabled={!tryText.trim()} onClick={tryIt}>בדוק</button>
          </div>
          {tryRes && (tryRes.length ? <ul>{tryRes.map((c) => <li key={c.id}><b>{c.name}</b> — {c.why}</li>)}</ul> : <div className="muted">אף LoRA לא ייבחר לבקשה הזו.</div>)}
        </div>
      )}
    </div>
  );
}
