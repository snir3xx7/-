import React, { useEffect, useState } from "react";
import { api, when } from "../api";
import Chat from "../Chat";
import { run } from "../ui";
import AutoProduce from "./AutoProduce";

export const currentPid = () => localStorage.getItem("pid") || "";
export const setCurrentPid = (p: string) => localStorage.setItem("pid", p);

export default function Home({ session, advanced }: { session: any; advanced?: boolean }) {
  const [projects, setProjects] = useState<any[]>([]);
  const [pid, setPid] = useState(currentPid());
  const [name, setName] = useState("");
  const load = async () => {
    const ps = await api.get("/api/projects");
    setProjects(ps);
    if (!ps.find((p: any) => p.id === pid) && ps[0]) {
      setPid(ps[0].id);
      setCurrentPid(ps[0].id);
    }
  };
  useEffect(() => {
    load();
  }, []);
  const create = async (n: string) => {
    const p = await run(api.post("/api/projects", { name: n }), "פרויקט נוצר");
    if (p) {
      setPid(p.id);
      setCurrentPid(p.id);
      await load();
    }
    return p;
  };
  const demoOpening = async () => {
    const p = await create("סצנת פתיחה (דמו)");
    if (!p) return;
    await run(api.post("/api/demo/assets", { project_id: p.id, kind: "object" }));
    await run(api.post("/api/demo/assets", { project_id: p.id, kind: "lighting" }), "נוספו שתי תמונות דמו סינתטיות");
  };
  const demoSong = async () => {
    const p = await create("משיר לקליפ (דמו)");
    if (!p) return;
    await run(api.post("/api/demo/assets", { project_id: p.id, kind: "song", duration: 24 }), "נוסף אות בדיקה סינתטי של 24 ש׳");
  };
  return (
    <>
    <AutoProduce projects={projects} onChanged={load} />
    {advanced && (<>
    <h3 className="section-title">מצב מתקדם: צ׳אט מפיק ופרויקטים — שליטה ידנית בכל שלב</h3>
    <div className="grid2" style={{ gridTemplateColumns: "300px 1fr" }}>
      <div className="col">
        <div className="panel">
          <h3>פרויקט</h3>
          <select
            aria-label="בחירת פרויקט"
            value={pid}
            onChange={(e) => {
              setPid(e.target.value);
              setCurrentPid(e.target.value);
            }}
            style={{ width: "100%" }}
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          {pid && (
            <div className="row" style={{ marginTop: 8 }}>
              <a href={`#/p/${pid}/brief`}>
                <button>פתח פרויקט</button>
              </a>
              <a href={`#/p/${pid}/board`}>
                <button>לוח שוטים</button>
              </a>
              <a href={`#/p/${pid}/production`}>
                <button>הפקה</button>
              </a>
            </div>
          )}
          <form
            className="row"
            style={{ marginTop: 10 }}
            onSubmit={(e) => {
              e.preventDefault();
              if (name.trim()) create(name.trim()).then(() => setName(""));
            }}
          >
            <input aria-label="שם פרויקט חדש" placeholder="שם פרויקט חדש" value={name} onChange={(e) => setName(e.target.value)} className="grow" />
            <button className="primary" disabled={!name.trim()}>
              צור
            </button>
          </form>
        </div>
        <div className="panel">
          <h3>פרויקטי דמו</h3>
          <p className="muted">יוצרים נכסים סינתטיים מסומנים, כדי לנסות את כל הזרימה בלי מודלים.</p>
          <div className="col">
            <button onClick={demoOpening}>סצנת פתיחה — חפץ + תאורה</button>
            <button onClick={demoSong}>משיר לקליפ — אות בדיקה 24 ש׳</button>
          </div>
        </div>
        <div className="panel">
          <h3>פרויקטים אחרונים</h3>
          {projects.slice(0, 8).map((p) => (
            <div key={p.id} className="row">
              <a href={`#/p/${p.id}/brief`} onClick={() => setCurrentPid(p.id)}>
                {p.name}
              </a>
              <span className="muted">{when(p.updated)}</span>
            </div>
          ))}
          <p className="muted" style={{ fontSize: 12 }}>
            נשמרים ב: <code>{session.data_dir}</code>
          </p>
        </div>
      </div>
      <div style={{ height: "75vh", minHeight: 480 }}>
        {pid ? (
          <Chat pid={pid} llm={session.llm} onChanged={load} />
        ) : (
          <div className="empty">צור פרויקט כדי להתחיל לדבר עם המפיק הראשי.</div>
        )}
      </div>
    </div>
    </>)}
    </>
  );
}
