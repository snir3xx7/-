import React, { useEffect, useState } from "react";
import { api } from "../api";

// The user's own "AI studio" (port 8770) inside this studio: started here if it is off, then shown in place.

export default function AiStudio() {
  const [st, setSt] = useState<any>(null);
  const [msg, setMsg] = useState("בודק אם הסטודיו AI פועל…");
  const [err, setErr] = useState("");

  const boot = async () => {
    setErr("");
    try {
      const s = await api.get("/api/aistudio");
      if (s.running) return setSt(s);
      if (!s.script) {
        setSt(s);
        return setErr(s.why_he || "הסטודיו AI לא נמצא");
      }
      setMsg("מפעיל את הסטודיו AI… (כמה שניות)");
      const r: any = await api.post("/api/aistudio/start");
      setSt(r);
      if (!r.ok) setErr(r.error || "ההפעלה לא הצליחה");
    } catch (e: any) {
      setErr(e?.message || String(e));
    }
  };
  useEffect(() => {
    boot();
  }, []);

  if (st?.running)
    return (
      <div className="aistudio">
        <div className="aistudio-bar">
          <span>🎨 סטודיו AI</span>
          <span className="spacer" />
          <a href={st.url} target="_blank" rel="noreferrer">פתח בחלון נפרד ↗</a>
          <button
            className="small"
            onClick={async () => {
              if (!confirm("לכבות את הסטודיו AI? הוא יופעל שוב לבד כשתחזור למסך הזה.")) return;
              await api.post("/api/aistudio/stop").catch(() => {});
              location.hash = "#/home";
            }}
          >
            ⏹ כבה סטודיו AI
          </button>
        </div>
        <iframe title="סטודיו AI" src={st.url} className="aistudio-frame" />
      </div>
    );
  return (
    <div className="hero">
      <div className="hero-card" style={{ textAlign: "center" }}>
        <h2>🎨 סטודיו AI</h2>
        {!err && (
          <p>
            <span className="spinner" /> {msg}
          </p>
        )}
        {err && (
          <>
            <div className="blocker">{err}</div>
            <button className="primary" onClick={boot}>נסה שוב</button>
          </>
        )}
      </div>
    </div>
  );
}
