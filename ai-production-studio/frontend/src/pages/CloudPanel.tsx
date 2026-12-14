import React, { useEffect, useState } from "react";
import { api } from "../api";
import { run } from "../ui";

// Optional ChatGPT / Grok for chosen agents. Off until the user agrees; text only; their own key.
const PLANNERS = ["preprod", "director", "visual", "writer", "prompt_engineer", "qc"];

function ProviderCard({ id, p, onChange }: { id: string; p: any; onChange: () => void }) {
  const [key, setKey] = useState("");
  const [models, setModels] = useState<string[] | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const saveKey = async (k: string) => {
    if (await run(api.post("/api/cloud/key", { provider: id, key: k }), k ? "המפתח נשמר" : "המפתח נמחק")) {
      setKey("");
      onChange();
    }
  };
  const test = async () => {
    setBusy(true);
    setMsg("");
    const r: any = await run(api.post(`/api/cloud/test/${id}`));
    setBusy(false);
    if (!r) return;
    if (r.ok) {
      setModels(r.models);
      setMsg(`✓ המפתח עובד — נמצאו ${r.models.length} מודלים. בחר אחד:`);
    } else setMsg("✗ " + r.reason_he);
  };
  const pick = async (m: string) => {
    if (await run(api.patch("/api/settings", { cloud: { providers: { [id]: { model: m } } } }), "נבחר " + m)) onChange();
  };
  return (
    <div className="panel" style={{ flex: 1, minWidth: 280 }}>
      <h4 style={{ marginTop: 0 }}>{p.name} <span className="muted">({p.company})</span> {p.ready ? "🟢 מוכן" : "⚪"}</h4>
      <div style={{ marginBottom: 8 }}>
        <label style={{ display: "block", marginBottom: 4 }}>מפתח API {p.has_key && <span className="muted">— נשמר ({p.key_hint})</span>}</label>
        <input type="password" dir="ltr" style={{ width: "100%" }} autoComplete="off" value={key} placeholder={p.has_key ? "להחלפה: הדבק מפתח חדש" : "הדבק כאן את המפתח"}
            onChange={(e) => setKey(e.target.value)} aria-label={`מפתח ${p.name}`} />
        <div className="row" style={{ marginTop: 6 }}>
          <button disabled={key.trim().length < 20} onClick={() => saveKey(key)}>שמור מפתח</button>
          {p.has_key && <button className="danger" onClick={() => confirm("למחוק את המפתח מהמחשב?") && saveKey("")}>מחק</button>}
        </div>
        <div className="muted" style={{ marginTop: 6 }}>יוצרים מפתח באתר <span dir="ltr">{p.keys_page}</span> (צריך אמצעי תשלום אצלם). המפתח נשמר רק במחשב שלך, בקובץ נפרד, ולא מוצג שוב.</div>
      </div>
      <div className="row">
        <button disabled={!p.has_key || busy} onClick={test}>{busy ? "בודק…" : "בדוק חיבור"}</button>
        <span>מודל: <b dir="ltr">{p.model || "לא נבחר"}</b></span>
      </div>
      {msg && <div className="muted" style={{ marginTop: 6 }}>{msg}</div>}
      {models && models.length > 0 && (
        <select dir="ltr" value={p.model} onChange={(e) => pick(e.target.value)} style={{ marginTop: 6 }} aria-label={`מודל ${p.name}`}>
          <option value="">— בחר מודל —</option>
          {models.map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
      )}
      {!p.ready && p.why_not && <div className="muted" style={{ marginTop: 6 }}>עוד לא פעיל: {p.why_not}</div>}
    </div>
  );
}

export default function CloudPanel() {
  const [st, setSt] = useState<any>(null);
  const [agents, setAgents] = useState<any[]>([]);
  const [agree, setAgree] = useState(false);
  const load = async () => {
    setSt(await api.get("/api/cloud/status"));
    setAgents(((await api.get("/api/agents")).agents || []).filter((a: any) => PLANNERS.includes(a.id)));
  };
  useEffect(() => {
    load().catch(() => {});
  }, []);
  if (!st) return null;
  const enable = async (on: boolean) => {
    if (await run(api.post("/api/cloud/enable", { enabled: on, consent: on && agree }), on ? "מסלול הענן הופעל" : "מסלול הענן כובה — הכול חוזר למקומי")) {
      setAgree(false);
      load();
    }
  };
  const setAgent = async (a: any, model: string) => {
    if (await run(api.patch(`/api/agents/${a.id}`, { model }), "נשמר")) load();
  };
  return (
    <div className="panel cloud-panel">
      <h3>🧠 ChatGPT ו־Grok לסוכני התכנון <span className="muted">(רשות, בתשלום אצלם)</span></h3>
      <ul>
        <li><b>מה יוצא מהמחשב:</b> רק טקסט — הבקשה שלך והחלקים בפרויקט שהסוכן רשאי לקרוא (בריף, שוטים, תסריט, שמות קבצים).</li>
        <li><b>מה לא יוצא אף פעם:</b> תמונות, וידאו, שמע וקבצים. הרינדור נשאר במחשב.</li>
        <li><b>עלות:</b> החברה גובה לפי שימוש מהמפתח שלך. אם אין יתרה — הסוכן ממשיך לבד במודל המקומי.</li>
        <li><b>תוכן:</b> ל־ChatGPT ול־Grok יש כללי תוכן משלהם. אל תשתמש בזה לתוכן למבוגרים — זה עלול לחסום את החשבון שלך אצלם. הסטודיו AI לא מחובר לזה בכלל.</li>
        <li>כל שליחה נרשמת ביומן: מתי, לאיזו חברה, וכמה תווים — בלי הטקסט עצמו ובלי המפתח.</li>
      </ul>
      {!st.enabled ? (
        <div className="col" style={{ gap: 8 }}>
          <label className="row"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} /> אני מבין שטקסט מהפרויקט יישלח לחברה שאבחר, ושייתכן חיוב בחשבון שלי אצלה</label>
          <div><button className="primary" disabled={!agree} onClick={() => enable(true)}>הפעל מסלול ענן</button></div>
        </div>
      ) : (
        <div className="row">
          <span className="grow">🟢 מופעל מאז {new Date(Number(st.consent_at) * 1000).toLocaleString("he-IL", { dateStyle: "short", timeStyle: "short" })}</span>
          <button className="danger" onClick={() => enable(false)}>כבה — הכול חוזר למקומי</button>
        </div>
      )}
      {st.enabled && (
        <>
          <div className="row" style={{ alignItems: "stretch", flexWrap: "wrap", marginTop: 10 }}>
            {Object.entries(st.providers).map(([id, p]: any) => <ProviderCard key={id} id={id} p={p} onChange={load} />)}
          </div>
          <h4>איזה סוכן חושב עם מה</h4>
          <table className="cloud-agents">
            <tbody>
              {agents.map((a) => (
                <tr key={a.id}>
                  <td><b>{a.name}</b></td>
                  <td>
                    <select value={a.model} onChange={(e) => setAgent(a, e.target.value)} aria-label={`מודל ל${a.name}`}>
                      <option value="local-llm">💻 מקומי (חינם)</option>
                      <option value="cloud:openai" disabled={!st.providers.openai.ready && a.model !== "cloud:openai"}>ChatGPT{st.providers.openai.ready ? "" : " — לא מוכן"}</option>
                      <option value="cloud:xai" disabled={!st.providers.xai.ready && a.model !== "cloud:xai"}>Grok{st.providers.xai.ready ? "" : " — לא מוכן"}</option>
                      <option value="template">תבנית בלי מודל</option>
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <span className="muted">אם החברה לא עונה (מפתח, יתרה, אינטרנט) — הסוכן ממשיך במודל המקומי ורושם למה.</span>
        </>
      )}
      {!st.enabled && st.agents?.length > 0 && <div className="muted">כשהמסלול כבוי, גם סוכנים שסומנו ל־ChatGPT/Grok עובדים במקומי.</div>}
    </div>
  );
}
