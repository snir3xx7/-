import React, { useEffect, useState } from "react";
import { api } from "../api";
import { run } from "../ui";

export default function Settings() {
  const [s, setS] = useState<any>(null);
  const [sess, setSess] = useState<any>(null);
  const [folder, setFolder] = useState("");
  useEffect(() => {
    api.get("/api/settings").then(setS);
    api.get("/api/session").then(setSess);
  }, []);
  const save = async (patch: any) => {
    const r = await run(api.patch("/api/settings", patch), "נשמר");
    if (r) {
      setS(r);
      window.dispatchEvent(new Event("studio:settings"));
    }
  };
  if (!s) return <div className="muted">טוען…</div>;
  return (
    <div className="col" style={{ maxWidth: 900 }}>
      <h2>הגדרות</h2>
      <div className="panel">
        <h3>מצב אישורים ברירת מחדל</h3>
        {[
          ["milestones", "אישור בכל אבן דרך"],
          ["concept_test_roughcut", "אישור קונספט וטייק מבחן, ואז רק אישור עריכה גסה"],
          ["auto", "אוטומטי בתוך התקציב המאושר"],
        ].map(([k, l]) => (
          <label key={k} className="row"><input type="radio" checked={s.approval_mode === k} onChange={() => save({ approval_mode: k })} /> {l}</label>
        ))}
        <p className="muted">גם במצב אוטומטי: חריגה מתקציב, התקנה, ענן, שינוי החלטה נעולה או טייק חסר הכרחי — דורשים אישור.</p>
      </div>
      <div className="panel">
        <h3>אוטומציה מלאה — אישור קבוע מראש (פעיל כברירת מחדל)</h3>
        <label className="row">
          <input type="checkbox" checked={!!s.automation?.enabled}
            onChange={(e) => save({ automation: { ...s.automation, enabled: e.target.checked } })} />
          אני מאשר מראש הפקות אוטומטיות (״הפק מאפס…״, ״הפק סרט מוגמר״) בתוך המגבלות האלה, בלי לעצור לשאול אותי
        </label>
        <label className="row">
          <input type="checkbox" checked={!!s.automation?.unlimited} disabled={!s.automation?.enabled}
            onChange={(e) => save({ automation: { ...s.automation, unlimited: e.target.checked } })} />
          ללא מגבלות (עוצר רק אם הדיסק כמעט מלא)
        </label>
        <label className="row">
          <input type="checkbox" checked={s.automation?.lookbook !== false}
            onChange={(e) => save({ automation: { ...s.automation, lookbook: e.target.checked } })} />
          לפני הצילום: ליצור לוק ויזואלי — תמונה לכל דמות, לוקיישן ואביזר ופריים לכל שוט (צריך מנוע תמונות: MLX או ComfyUI)
        </label>
        <label className="row">
          <input type="checkbox" checked={s.llm?.unload_before_heavy !== false}
            onChange={(e) => save({ llm: { unload_before_heavy: e.target.checked } })} />
          לפני רינדור תמונה/וידאו: לפרוק את מודל השיחה מ־Ollama כדי לפנות זיכרון (הוא נטען שוב לבד כשצריך)
        </label>
        <label className="row" style={{ flexWrap: "wrap" }}>
          מודל ראייה לבדיקת זהות הדמויות (רשות, ריק = המודל הראשי):
          <input dir="ltr" style={{ width: 200 }} defaultValue={s.llm?.qc_vision_model || ""} placeholder="qwen2.5vl:7b"
            onBlur={(e) => save({ llm: { qc_vision_model: e.target.value.trim().slice(0, 120) } })} />
          <span className="muted" style={{ fontSize: 12 }}>מודל קטן תופס פחות זיכרון. צריך להיות מותקן כבר ב־Ollama — האולפן לא מוריד אותו.</span>
        </label>
        <div className="row" style={{ gap: 16, marginTop: 6, opacity: s.automation?.unlimited ? 0.4 : 1 }}>
          <label>עד <input type="number" min={1} max={200} style={{ width: 70 }} defaultValue={s.automation?.max_shots}
            onBlur={(e) => save({ automation: { ...s.automation, max_shots: Number(e.target.value) } })} /> שוטים</label>
          <label>עד <input type="number" min={1} max={1440} style={{ width: 70 }} defaultValue={s.automation?.max_minutes}
            onBlur={(e) => save({ automation: { ...s.automation, max_minutes: Number(e.target.value) } })} /> דקות רנדר</label>
          <label>עד <input type="number" min={1} max={500} style={{ width: 70 }} defaultValue={s.automation?.max_gb}
            onBlur={(e) => save({ automation: { ...s.automation, max_gb: Number(e.target.value) } })} /> GB</label>
        </div>
        <p className="muted">
          הבדיקה היא לפי המקרה הגרוע: כל שוט × כל הניסיונות, לפי טייק מבחן שנמדד בפועל. אם אין מדידה, או שהיא חורגת
          מהמגבלה, ההפקה עוצרת ושואלת. התקנות, ענן וגישה לקבצים מחוץ לפרויקט תמיד דורשים אישור נפרד. כל אישור אוטומטי
          נרשם ביומן.
        </p>
        <div className="field">
          <label>מנוע ברירת מחדל ליצירה מאפס</label>
          <select value={s.video_engine || ""} onChange={(e) => save({ video_engine: e.target.value })}>
            <option value="auto">אוטומטי — מה שמחובר (ComfyUI, אחריו LTX, אחריו MLX)</option>
            <option value="">— לשאול אותי —</option>
            <option value="comfyui">ComfyUI (וידאו שנוצר במודל)</option>
            <option value="ltx">LTX-2.3 (וידאו עם סאונד, מקומי)</option>
            <option value="mlx">MLX (סטילס → אנימטיק)</option>
            <option value="demo">דמו (בדיקת המערכת בלבד, מסומן DEMO)</option>
          </select>
        </div>
      </div>
      <div className="panel">
        <h3>תור עבודה</h3>
        <div className="field">
          <label>רנדר כבד במקביל</label>
          <select value={s.queue.heavy_concurrency} onChange={(e) => save({ queue: { heavy_concurrency: Number(e.target.value) } })}>
            {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n}{n === 1 ? " (מומלץ ל־Mac)" : " — רק אחרי בדיקה"}</option>)}
          </select>
        </div>
        <div className="field">
          <label>ניסיונות מרביים לשוט</label>
          <input type="number" min={1} max={10} defaultValue={s.queue.max_attempts} onBlur={(e) => save({ queue: { max_attempts: Number(e.target.value) } })} />
        </div>
      </div>
      <div className="panel">
        <h3>קבצים</h3>
        <div className="field">
          <label>גודל העלאה מרבי (MB)</label>
          <input type="number" min={1} defaultValue={s.uploads.max_mb} onBlur={(e) => save({ uploads: { max_mb: Number(e.target.value) } })} />
        </div>
        <div className="field"><label>תיקיית נתונים</label><code>{sess?.data_dir}</code></div>
        <div className="field">
          <label>תיקיות נוספות מאושרות</label>
          <div className="col">
            {(s.allowed_folders || []).map((f: string) => (
              <div key={f} className="row"><code className="grow">{f}</code><button className="small" onClick={() => save({ allowed_folders: s.allowed_folders.filter((x: string) => x !== f) })}>הסר</button></div>
            ))}
            <div className="row">
              <input dir="ltr" className="grow" placeholder="/Users/…/Movies/Studio" value={folder} onChange={(e) => setFolder(e.target.value)} aria-label="תיקייה נוספת" />
              <button disabled={!folder} onClick={() => save({ allowed_folders: [...(s.allowed_folders || []), folder] }).then(() => setFolder(""))}>אשר תיקייה</button>
            </div>
            <span className="muted">רק תיקיות שבחרת במפורש. תיקיית הבית כולה לא מתקבלת.</span>
          </div>
        </div>
      </div>
      <div className="panel">
        <h3>אבטחה ופרטיות</h3>
        <ul>
          <li>השרת מאזין רק ל־127.0.0.1 — לא נגיש מהרשת.</li>
          <li>סשן מקומי + בדיקת Origin/Host: דפי אינטרנט אחרים לא יכולים לשלוח פקודות.</li>
          <li>אין טלמטריה, אין העלאת מדיה, אין shell חופשי או sudo. רק כלים מאושרים עם ארגומנטים מובנים.</li>
          <li>כל פעולת כלי נרשמת ביומן (בלי מפתחות).</li>
        </ul>
      </div>
    </div>
  );
}
