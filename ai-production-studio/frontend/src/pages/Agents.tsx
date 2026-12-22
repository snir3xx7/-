import React, { useEffect, useState } from "react";
import { api } from "../api";
import { Modal, run } from "../ui";

const SECTIONS = ["brief", "script", "characters", "scenes", "shots", "continuity", "references", "assets", "takes", "music", "timeline", "production"];

function AgentForm({ a, tools, skills, onSave, onClose }: any) {
  const [f, setF] = useState<any>({ ...a });
  const toggle = (k: string, v: string) => setF({ ...f, [k]: f[k].includes(v) ? f[k].filter((x: string) => x !== v) : [...f[k], v] });
  return (
    <Modal title={a.id ? `עריכת סוכן: ${a.name}` : "סוכן חדש"} onClose={onClose} wide>
      <div className="field"><label>שם</label><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
      <div className="field"><label>משימה</label><textarea value={f.mission} onChange={(e) => setF({ ...f, mission: e.target.value })} /></div>
      <div className="field">
        <label>קלט (רק חלקים אלה יועברו)</label>
        <div className="chips">{SECTIONS.map((s) => <label key={s} className="chip"><input type="checkbox" checked={f.inputs.includes(s)} onChange={() => toggle("inputs", s)} />{s}</label>)}</div>
      </div>
      <div className="field"><label>פלט</label><input dir="ltr" value={f.outputs} onChange={(e) => setF({ ...f, outputs: e.target.value })} /></div>
      <div className="field">
        <label>מודל</label>
        <select value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })}>
          <option value="local-llm">מודל שיחה מקומי (אם זמין; אחרת תבנית מסומנת)</option>
          <option value="template">תבנית בלבד</option>
          <option value="cloud:openai">ChatGPT (ענן, בתשלום — צריך הפעלה במסך פרטיות)</option>
          <option value="cloud:xai">Grok (ענן, בתשלום — צריך הפעלה במסך פרטיות)</option>
          <option value="cloud:inferway">Inferway (ענן, מכסה חינמית — צריך הפעלה במסך פרטיות)</option>
          <option value="cloud:malibu">Malibu (ענן, רק לנתוני דמה — צריך הפעלה במסך פרטיות)</option>
        </select>
      </div>
      <div className="field">
        <label>סקילים (טקסט בלבד)</label>
        <div className="chips">
          {skills.length === 0 && <span className="muted">אין סקילים פעילים</span>}
          {skills.map((s: any) => <label key={s.id} className="chip"><input type="checkbox" checked={f.skills.includes(s.id)} onChange={() => toggle("skills", s.id)} />{s.name}</label>)}
        </div>
      </div>
      <div className="field">
        <label>כלים מותרים</label>
        <div className="chips">{Object.entries(tools).map(([k, v]: any) => <label key={k} className="chip" title={v}><input type="checkbox" checked={f.tools.includes(k)} onChange={() => toggle("tools", k)} />{k}</label>)}</div>
      </div>
      <div className="field">
        <label>תקציב</label>
        <div className="row">
          זמן (ש׳) <input type="number" style={{ width: 90 }} value={f.budget.seconds} onChange={(e) => setF({ ...f, budget: { ...f.budget, seconds: Number(e.target.value) } })} />
          קריאות <input type="number" style={{ width: 70 }} value={f.budget.calls} onChange={(e) => setF({ ...f, budget: { ...f.budget, calls: Number(e.target.value) } })} />
        </div>
      </div>
      <label className="row"><input type="checkbox" checked={f.enabled} onChange={(e) => setF({ ...f, enabled: e.target.checked })} /> פעיל</label>
      <div className="row" style={{ marginTop: 10 }}>
        <button className="primary" onClick={() => onSave(f)}>שמור</button>
        <button onClick={onClose}>ביטול</button>
      </div>
    </Modal>
  );
}

export default function Agents() {
  const [data, setData] = useState<any>(null);
  const [skills, setSkills] = useState<any[]>([]);
  const [edit, setEdit] = useState<any>(null);
  const load = async () => {
    setData(await api.get("/api/agents"));
    setSkills((await api.get("/api/skills")).filter((s: any) => s.state === "active"));
  };
  useEffect(() => {
    load();
  }, []);
  if (!data) return <div className="muted">טוען…</div>;
  const save = async (f: any) => {
    const body = { name: f.name, mission: f.mission, inputs: f.inputs, outputs: f.outputs, model: f.model, skills: f.skills, tools: f.tools, budget: f.budget, enabled: f.enabled };
    const r = f.id ? await run(api.patch(`/api/agents/${f.id}`, body), "נשמר") : await run(api.post("/api/agents", body), "נוצר");
    if (r) {
      setEdit(null);
      load();
    }
  };
  return (
    <div className="col">
      <div className="row">
        <h2 className="grow">רישום סוכנים</h2>
        <button className="primary" onClick={() => setEdit({ name: "", mission: "", inputs: [], outputs: "", model: "local-llm", skills: [], tools: [], budget: { seconds: 180, calls: 3 }, enabled: true })}>סוכן חדש</button>
      </div>
      <div className="note">
        סקיל = יכולת טקסטואלית חוזרת · סוכן = תפקיד · כלי = פעולה שהשרת מאשר ומריץ. סוכן לא יכול להרחיב לעצמו הרשאות: הרישום נערך רק כאן. מגבלות: עומק {data.limits.max_depth}, עד {data.limits.max_tasks} משימות בריצה, מניעת לולאות ותפוגת זמן לכל משימה.
      </div>
      <table>
        <thead><tr><th>סוכן</th><th>משימה</th><th>קלט</th><th>מודל</th><th>כלים</th><th>תקציב</th><th>מצב</th><th></th></tr></thead>
        <tbody>
          {data.agents.map((a: any) => (
            <tr key={a.id} style={{ opacity: a.enabled ? 1 : 0.5 }}>
              <td><b>{a.name}</b>{a.builtin && <div className="muted">מובנה</div>}</td>
              <td>{a.mission}</td>
              <td className="mono">{a.inputs.join(", ")}</td>
              <td>{a.model === "template" ? "תבנית" : a.model === "cloud:openai" ? "ChatGPT ☁️" : a.model === "cloud:xai" ? "Grok ☁️" : a.model === "cloud:inferway" ? "Inferway ☁️" : a.model === "cloud:malibu" ? "Malibu ☁️" : "מקומי"}</td>
              <td className="mono">{a.tools.join(", ")}</td>
              <td>{a.budget.seconds}ש׳ / {a.budget.calls}</td>
              <td>{a.enabled ? "פעיל" : "מושבת"}</td>
              <td className="row small">
                <button onClick={() => setEdit(a)}>ערוך</button>
                <button onClick={async () => { await run(api.post(`/api/agents/${a.id}/duplicate`), "שוכפל"); load(); }}>שכפל</button>
                <button onClick={async () => { await run(api.patch(`/api/agents/${a.id}`, { enabled: !a.enabled })); load(); }}>{a.enabled ? "השבת" : "הפעל"}</button>
                {!a.builtin && <button className="danger" onClick={async () => { if (confirm("למחוק סוכן?")) { await run(api.post(`/api/agents/${a.id}/delete`, { confirm: true })); load(); } }}>מחק</button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {edit && <AgentForm a={edit} tools={data.tools} skills={skills} onSave={save} onClose={() => setEdit(null)} />}
    </div>
  );
}
