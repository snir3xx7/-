import React, { useEffect, useState } from "react";
import { api } from "../api";
import { run } from "../ui";

// Access from the user's phone through Tailscale: off until turned on here, phones join with a one-time code.

export default function PhoneAccess() {
  const [st, setSt] = useState<any>(null);
  const [code, setCode] = useState<any>(null);
  const [ai, setAi] = useState(false);
  const load = () => api.get("/api/remote/status").then((r) => { setSt(r); setAi(!!r.aistudio); }).catch(() => {});
  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (!code) return;
    const t = setInterval(() => { if (Date.now() / 1000 > code.until) setCode(null); }, 5000);
    return () => clearInterval(t);
  }, [code]);
  if (!st) return <div className="panel muted">בודק את Tailscale…</div>;
  const ready = st.installed && st.running && st.host;
  return (
    <div className="panel phone-access">
      <h3>📱 גישה מהטלפון</h3>
      {st.this_is_phone ? (
        <p>אתה מחובר עכשיו מהטלפון ✓. הפעלה, כיבוי וצימוד של טלפונים נעשים רק מהמחשב עצמו.</p>
      ) : (
        <>
          <p className="muted">
            שולטים באולפן מהטלפון כשאתה לא ליד המחשב: כותבים בקשה, רואים את ההתקדמות ומקבלים את הסרטון. הכול רץ על המחשב הזה.
            החיבור עובר ב־Tailscale, רשת פרטית ומוצפנת של המכשירים שלך בלבד. האולפן לא נפתח לאינטרנט.
          </p>
          <ol className="steps-list">
            <li className={st.installed ? "done" : ""}>Tailscale מותקן במחשב {st.installed ? "✓" : "— עדיין לא"}</li>
            <li className={st.running ? "done" : ""}>מחובר לחשבון Tailscale {st.running ? "✓" : "— עדיין לא"}</li>
            <li className={st.host ? "done" : ""}>שם למחשב ברשת {st.host ? <>✓ <code dir="ltr">{st.host}</code></> : "— עדיין לא"}</li>
            <li className={st.enabled ? "done" : ""}>גישה מהטלפון {st.enabled ? "פועלת ✓" : "כבויה"}</li>
          </ol>
          {st.why_he && <p className="warn">{st.why_he}</p>}
          {!st.enabled && (
            <>
              <label className="row">
                <input type="checkbox" checked={ai} onChange={(e) => setAi(e.target.checked)} />
                גם סטודיו AI (נפתח בטלפון בכתובת נפרדת)
              </label>
              <button disabled={!ready} onClick={async () => { const r = await run(api.post("/api/remote/enable", { aistudio: ai })); if (r) load(); }}>
                📱 הפעל גישה מהטלפון
              </button>
            </>
          )}
          {st.enabled && (
            <>
              <p>
                הכתובת בטלפון: <b dir="ltr">{st.url}</b>
                {st.aistudio_url && <> · סטודיו AI: <b dir="ltr">{st.aistudio_url}</b></>}
              </p>
              {code ? (
                <div className="pair-code">
                  <div>בטלפון: פתח <b dir="ltr">{code.url}</b> והקלד</div>
                  <div className="big-code" dir="ltr">{code.code.slice(0, 3)} {code.code.slice(3)}</div>
                  <div className="muted">בתוקף ל־10 דקות, לשימוש אחד</div>
                </div>
              ) : (
                <button onClick={async () => { const r = await run(api.post("/api/remote/code")); if (r) setCode(r); }}>🔑 צור קוד צימוד לטלפון</button>
              )}{" "}
              <button className="ghost danger" onClick={async () => {
                if (!confirm("לכבות את הגישה מהטלפון? הטלפונים לא יוכלו להתחבר עד שתפעיל שוב.")) return;
                const r = await run(api.post("/api/remote/disable")); if (r) { setCode(null); load(); }
              }}>כבה גישה מהטלפון</button>
            </>
          )}
        </>
      )}
      {st.devices?.length > 0 && (
        <>
          <h4>מכשירים מצומדים</h4>
          <ul className="devices">
            {st.devices.map((d: any) => (
              <li key={d.id}>
                📱 {d.name} <span className="muted">· נראה לאחרונה {new Date(d.last_seen * 1000).toLocaleString("he-IL")}</span>{" "}
                {!st.this_is_phone && (
                  <button className="small ghost" onClick={async () => {
                    if (!confirm(`לנתק את ״${d.name}״? הוא יצטרך קוד חדש כדי להתחבר שוב.`)) return;
                    await run(api.del(`/api/remote/devices/${d.id}`));
                    load();
                  }}>נתק</button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      <label className="row">
        <input type="checkbox" checked={st.keep_awake} disabled={st.this_is_phone}
          onChange={async (e) => setSt({ ...st, ...(await api.post("/api/remote/keep_awake", { on: e.target.checked })) })} />
        להשאיר את המחשב ער כשהגישה מהטלפון פועלת או כשהפקה רצה {st.awake && <span className="muted">(ער עכשיו)</span>}
      </label>
      <p className="muted" style={{ fontSize: 12 }}>
        המחשב צריך להיות דלוק ומחובר לחשמל. אם סוגרים את המכסה המחשב נרדם, אלא אם מחובר אליו מסך חיצוני.
      </p>
    </div>
  );
}
