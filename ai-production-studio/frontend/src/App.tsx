import React, { useEffect, useState } from "react";
import { api } from "./api";
import { Toasts, run, toast } from "./ui";
import Home from "./pages/Home";
import ProjectPage from "./pages/Project";
import StatusPage from "./pages/Status";
import Connections from "./pages/Connections";
import Agents from "./pages/Agents";
import Skills from "./pages/Skills";
import Settings from "./pages/Settings";
import Audit from "./pages/Audit";
import ProductionsPage from "./pages/Productions";
import AiStudio from "./pages/AiStudio";

function useHash() {
  const [h, setH] = useState(location.hash || "#/home");
  useEffect(() => {
    const f = () => setH(location.hash || "#/home");
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  return h;
}

export const go = (h: string) => (location.hash = h);

export default function App() {
  const hash = useHash();
  const [session, setSession] = useState<any>(null);
  const [authErr, setAuthErr] = useState("");
  const [adv, setAdv] = useState(!!localStorage.getItem("advanced"));
  useEffect(() => {
    api
      .get("/api/session")
      .then(setSession)
      .catch((e) => setAuthErr(e.message));
    // settings screens announce changes, so the model name in the top bar never shows a stale value
    const refresh = () => api.get("/api/session").then(setSession).catch(() => {});
    window.addEventListener("studio:settings", refresh);
    return () => window.removeEventListener("studio:settings", refresh);
  }, []);
  if (authErr)
    return (
      <div className="main" style={{ maxWidth: 640, margin: "60px auto" }}>
        <h2>אולפן הפקה AI</h2>
        <div className="blocker">
          <b>אין סשן מקומי.</b>
          <p>פתח את האולפן בלחיצה כפולה על Start-Studio.command — הוא פותח את הדפדפן עם קישור פתיחה מאובטח.</p>
          <p className="muted">{authErr}</p>
        </div>
      </div>
    );
  if (!session) return <div className="main">טוען…</div>;
  const parts = hash.replace(/^#\//, "").split("/");
  if (parts[0] === "p" && !parts[1]) parts[1] = localStorage.getItem("pid") || "";
  const known = ["home", "my", "ai", "p", "status", "connections", "agents", "skills", "settings", "audit"];
  // unknown route, or a project route with no project yet → home screen
  const page = known.includes(parts[0]) && !(parts[0] === "p" && !parts[1]) ? parts[0] : "home";
  const nav = (id: string, label: string) => (
    <a className={`nav ${page === id ? "on" : ""}`} href={`#/${id}`}>
      {label}
    </a>
  );
  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">🎬 אולפן הפקה AI</span>
        {nav("home", "🎬 יצירה")}
        {nav("my", "📂 ההפקות שלי")}
        {nav("ai", "🎨 סטודיו AI")}
        {nav("settings", "⚙️ הגדרות")}
        {adv && (
          <>
            <span className="nav-sep" />
            {nav("p", "פרויקט")}
            {nav("status", "מצב הפקה")}
            {nav("connections", "חיבורים")}
            {nav("agents", "סוכנים")}
            {nav("skills", "סקילים")}
            {nav("audit", "יומן")}
          </>
        )}
        <button
          className={`small adv-toggle ${adv ? "on" : ""}`}
          title="מצב מתקדם: עריכה ידנית של כל שלב, חיבורים, סוכנים ויומן"
          onClick={() => {
            localStorage.setItem("advanced", adv ? "" : "1");
            setAdv(!adv);
          }}
        >
          {adv ? "🔧 מצב מתקדם: פועל" : "🔧 מצב מתקדם"}
        </button>
        <span className="spacer" />
        <span className="muted top-info" title={session.phone ? "מחובר מהטלפון דרך Tailscale" : "השרת מאזין רק למחשב הזה"}>
          {session.phone ? "📱 מהטלפון" : "127.0.0.1"} · {session.llm?.available ? `מודל: ${session.llm.model}` : "ללא מודל שיחה"}
        </span>
        {!session.phone && <button
          className="small danger"
          onClick={async () => {
            if (!confirm("לכבות הכול? (האולפן, הסטודיו AI ו־ComfyUI שהאולפן הפעיל.) עבודות פתוחות ימשיכו מהשלב האחרון בהפעלה הבאה.")) return;
            const r = await run(api.post("/api/shutdown"));
            if (r) document.body.innerHTML = `<div style="padding:40px;font-family:sans-serif" dir="rtl"><h2>הכול כבוי</h2><p>אפשר לסגור את הלשונית. להפעלה מחדש: לחיצה על האפליקציה ״אולפן הפקה AI״ (ב־Dock או בתיקיית האולפן).</p></div>`;
          }}
        >
          כבה הכול
        </button>}
      </header>
      <main className={`main ${page === "ai" ? "full" : ""}`}>
        {page === "home" && <Home session={session} advanced={adv} />}
        {page === "my" && <ProductionsPage />}
        {page === "ai" && <AiStudio />}
        {page === "p" && <ProjectPage pid={parts[1]} tab={parts[2] || "brief"} />}
        {page === "status" && <StatusPage />}
        {page === "connections" && <Connections />}
        {page === "agents" && <Agents />}
        {page === "skills" && <Skills />}
        {page === "settings" && <Settings />}
        {page === "audit" && <Audit />}
      </main>
      <Toasts />
    </div>
  );
}
