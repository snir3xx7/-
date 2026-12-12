import React, { useState } from "react";
import { api } from "../api";

// Update the studio from here: check what is new, then one click — no Terminal window.

async function waitForRestart() {
  const up = async () => {
    try {
      const r = await fetch("/api/session", { cache: "no-store" });
      return r.status === 200 || r.status === 401;
    } catch {
      return false;
    }
  };
  // first the studio goes down (it is replaced), then it comes back
  for (let i = 0; i < 60 && (await up()); i++) await new Promise((r) => setTimeout(r, 1000));
  for (let i = 0; i < 240; i++) {
    if (await up()) return true;
    await new Promise((r) => setTimeout(r, 1500));
  }
  return false;
}

export default function UpdatePanel() {
  const [info, setInfo] = useState<any>(null);
  const [busy, setBusy] = useState("");

  const check = async () => {
    setBusy("בודק…");
    try {
      setInfo(await api.get("/api/update"));
    } catch (e: any) {
      setInfo({ ok: false, he: e?.message || String(e) });
    }
    setBusy("");
  };
  const apply = async () => {
    setBusy("מעדכן… האולפן ייכבה לכמה שניות ויעלה מחדש לבד. אל תסגור את הלשונית.");
    try {
      const r: any = await api.post("/api/update/apply");
      if (!r.ok) {
        setBusy("");
        return setInfo({ ok: false, he: r.he });
      }
    } catch (e: any) {
      setBusy("");
      return setInfo({ ok: false, he: e?.message || String(e) });
    }
    if (await waitForRestart()) location.reload();
    else setBusy("האולפן עוד לא עלה. אם זה נמשך, פתח את האפליקציה ״אולפן הפקה AI״. פרטים: studio-data/logs/update.log");
  };

  return (
    <div className="panel update-panel">
      <h3>🔄 עדכונים — בלי Terminal</h3>
      {busy ? (
        <p>
          <span className="spinner" /> {busy}
        </p>
      ) : (
        <div className="row">
          <button onClick={check}>בדוק עדכונים</button>
          {info?.ok && <span className="muted">גרסה מותקנת: {info.current || "לא ידוע"}</span>}
        </div>
      )}
      {info && !info.ok && <div className="blocker">{info.he}</div>}
      {info?.ok && !busy && !info.has_update && <p>✓ יש לך כבר את הגרסה האחרונה.</p>}
      {info?.ok && !busy && info.has_update && !info.ready && <p>יש עדכון בדרך, אבל החבילה שלו עוד לא מוכנה. נסה שוב בעוד כמה דקות.</p>}
      {info?.ok && !busy && info.has_update && info.ready && (
        <>
          <p><b>יש עדכון ({info.latest}). מה חדש:</b></p>
          <ul className="update-notes">
            {info.notes.map((n: any, i: number) => (
              <li key={i}>
                <span className="muted">{n.date}</span> {n.text}
              </li>
            ))}
            {info.more > 0 && <li className="muted">… ועוד {info.more}</li>}
          </ul>
          <p className="muted small-text">
            מקור: {info.source} · גודל: {info.size} · נשמר בלי שינוי: {info.kept} · גיבוי של הגרסה הנוכחית: {info.backup}
          </p>
          <button className="primary" onClick={apply}>עדכן עכשיו</button>
        </>
      )}
    </div>
  );
}
