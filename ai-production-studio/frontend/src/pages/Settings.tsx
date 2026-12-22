import React, { useEffect, useState } from "react";
import { api } from "../api";
import { run, toast } from "../ui";
import UpdatePanel from "./UpdatePanel";
import CloudPanel from "./CloudPanel";
import LoraPanel from "./LoraPanel";
import PhoneAccess from "./PhoneAccess";

// The chat model in plain sight (it used to be only under "advanced → connections"): one click tests it and uses it.
function ModelPicker({ s, onSaved }: { s: any; onSaved: () => void }) {
  const [servers, setServers] = useState<any[] | null>(null);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    api.get("/api/system/check").then((c: any) => setServers(c.llm || [])).catch(() => setServers([]));
  }, []);
  const pick = async (base_url: string, model: string) => {
    setBusy(model);
    setMsg("");
    const r: any = await run(api.post("/api/llm/probe", { base_url, model, use_for: "main" }));
    setBusy("");
    if (r) {
      setMsg(r.applied_he || "");
      onSaved();
    }
  };
  return (
    <div className="panel">
      <h3>🧠 מודל השפה (מתכנן, במאי ובודק)</h3>
      {!servers && <p className="muted">מחפש מודלים במחשב…</p>}
      {servers && servers.length === 0 && (
        <p className="muted">לא נמצא Ollama או LM Studio פועל. בלי מודל האולפן עובד עם תבניות, והבדיקות החכמות לא מתבצעות.</p>
      )}
      {servers?.map((l: any) => (
        <div key={l.name} className="row" style={{ flexWrap: "wrap", gap: 6 }}>
          <span className="muted">{l.name}:</span>
          {l.models.map((m: string) => {
            const cur = s.llm?.model === m && s.llm?.enabled;
            const pr = s.llm?.probes?.[m]?.ok;
            return (
              <button key={m} dir="ltr" className={cur ? "primary" : ""} disabled={!!busy} onClick={() => pick(l.base_url, m)}
                title="בודק את המודל (שיחה בעברית, תכנון שוטים, תמונה) ומשתמש בו רק אם עבר">
                {busy === m ? "בודק… (עד 2 דקות)" : m}{cur ? " ✓" : ""}
                {pr ? ` ${pr.chat ? "💬" : ""}${pr.json ? "🎬" : ""}${pr.vision ? "👁" : ""}` : ""}
              </button>
            );
          })}
        </div>
      ))}
      {msg && <p>{msg}</p>}
      <p className="muted" style={{ fontSize: 12 }}>💬 שיחה בעברית · 🎬 תכנון שוטים · 👁 מבין תמונות. מודל עם ״32k״ בשם תופס פחות זיכרון.</p>
    </div>
  );
}

const gb = (b: number) => b >= 1e9 ? `${(b / 1e9).toFixed(1)}GB` : `${Math.max(1, Math.round(b / 1e6))}MB`;

// Takes no shot uses: see how much room they take, and move them to the Trash on request
function DiskCleanup() {
  const [r, setR] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const check = async () => { setBusy(true); try { setR(await api.get("/api/cleanup/takes")); } finally { setBusy(false); } };
  const clean = async () => {
    if (!r?.count) return;
    if (!confirm(`להעביר ${r.count} טייקים שלא נבחרו (${gb(r.bytes)}) ל${r.trash}?\n` +
      "הסרטים, הטייקים שנבחרו והקבצים שהעלית לא נוגעים בהם. אפשר להחזיר מהפח עד שמרוקנים אותו.")) return;
    setBusy(true);
    try {
      const x: any = await run(api.post("/api/cleanup/takes", {}));
      if (x) { toast(`הועברו לפח ${x.moved} קבצים · התפנו ${gb(x.bytes)}`); setR(await api.get("/api/cleanup/takes")); }
    } finally { setBusy(false); }
  };
  return (
    <div className="panel">
      <h3>🧹 מקום בדיסק</h3>
      <p className="muted">כל שוט מצולם כמה פעמים, ורק טייק אחד נכנס לסרט. אפשר לפנות את השאר.</p>
      <div className="row">
        <button onClick={check} disabled={busy}>{busy && !r ? "בודק…" : "בדוק כמה מקום אפשר לפנות"}</button>
        {r && r.count > 0 && <button className="primary" onClick={clean} disabled={busy}>🗑 העבר לפח {r.count} טייקים ({gb(r.bytes)})</button>}
      </div>
      {r && r.count === 0 && <p>✓ אין טייקים מיותרים — הכול בשימוש.</p>}
      {r && r.count > 0 && (
        <ul className="muted">
          {r.projects.slice(0, 8).map((p: any) => <li key={p.id}>{p.name}: {p.count} טייקים · {gb(p.bytes)}</li>)}
        </ul>
      )}
    </div>
  );
}

// The sketch as a guide video for LTX: needs one extra file (IC-LoRA Union Control). Nothing is downloaded from here.
function GuidePanel({ s, save }: { s: any; save: (p: any) => Promise<void> }) {
  const [g, setG] = useState<any>(null);
  const load = () => api.get("/api/blockout/guide-status").then(setG).catch(() => setG({ ok: false }));
  useEffect(() => { load(); }, [s.ltx?.ic_lora]);
  return (
    <div className="panel">
      <h3>🧊 סקיצה אפורה כמדריך ל־LTX</h3>
      <p>{g ? (g.ok ? "✓ פעיל: LTX מקבל את הסקיצה כסרטון עומק ומעתיק ממנה מצלמה, מיקום ותזמון." : `לא פעיל — ${g.why}. בינתיים המצלמה מהסקיצה נכתבת בפרומפט במילים.`) : "בודק…"}</p>
      <label className="row" style={{ flexWrap: "wrap" }}>
        קובץ IC-LoRA:
        <input dir="ltr" style={{ width: 380 }} defaultValue={s.ltx?.ic_lora || ""} placeholder="ריק = נמצא לבד במטמון של Hugging Face"
          onBlur={(e) => e.target.value.trim() !== (s.ltx?.ic_lora || "") && save({ ltx: { ic_lora: e.target.value.trim() } })} />
      </label>
      <label className="row">
        כמה חזק לעקוב אחרי הסקיצה:
        <input type="range" min={0.3} max={1} step={0.05} defaultValue={s.ltx?.guide_strength ?? 0.9}
          onMouseUp={(e) => save({ ltx: { guide_strength: Number((e.target as HTMLInputElement).value) } })}
          onKeyUp={(e) => save({ ltx: { guide_strength: Number((e.target as HTMLInputElement).value) } })} />
        <b className="ltr">{s.ltx?.guide_strength ?? 0.9}</b>
      </label>
      <p className="muted" style={{ fontSize: 12 }}>
        הקובץ הנדרש: Lightricks/LTX-2.3-22b-IC-LoRA-Union-Control (בערך 654MB, רישיון LTX-2 Community). האולפן לא מוריד אותו בעצמו —
        רק אחרי אישור מפורש שלך.
      </p>
    </div>
  );
}

const SECTIONS: [string, string][] = [
  ["general", "⭐ כללי"], ["auto", "🤖 אוטומציה"], ["engines", "🎬 מנועים"], ["lora", "🧩 LoRA"], ["phone", "📱 גישה מהטלפון"], ["disk", "💾 דיסק וקבצים"], ["privacy", "🔒 פרטיות"],
];

export default function Settings() {
  const [s, setS] = useState<any>(null);
  const [sess, setSess] = useState<any>(null);
  const [folder, setFolder] = useState("");
  const [cl, setCl] = useState<any>(null);
  const [sec, setSec] = useState(() => localStorage.getItem("settings_sec") || "general");
  const go = (k: string) => { setSec(k); localStorage.setItem("settings_sec", k); };
  const loadCl = () => api.get("/api/comfyui/launcher").then(setCl).catch(() => {});
  useEffect(() => {
    api.get("/api/settings").then(setS);
    api.get("/api/session").then(setSess);
    loadCl();
  }, []);
  const save = async (patch: any): Promise<void> => {
    const r = await run(api.patch("/api/settings", patch), "נשמר");
    if (r) {
      setS(r);
      window.dispatchEvent(new Event("studio:settings"));
    }
  };
  if (!s) return <div className="muted">טוען…</div>;
  return (
    <div className="col" style={{ maxWidth: 900, marginInline: "auto" }}>
      <h2>הגדרות</h2>
      <nav className="tabs settings-tabs" aria-label="קבוצות הגדרות">
        {SECTIONS.map(([k, l]) => <button key={k} className={sec === k ? "on" : ""} onClick={() => go(k)}>{l}</button>)}
      </nav>
      {sec === "general" && <>
      <UpdatePanel />
      <ModelPicker s={s} onSaved={() => api.get("/api/settings").then(setS)} />
      <div className="panel">
        <h3>🔔 הודעות</h3>
        <label className="row">
          <input type="checkbox" checked={s.notifications?.enabled !== false}
            onChange={(e) => save({ notifications: { enabled: e.target.checked } })} />
          הודעה של המחשב כשהפקה מוכנה או נעצרת (גם כשהדפדפן סגור)
        </label>
      </div>
      <div className="panel">
        <h3>🎨 הסטודיו AI בתוך האולפן</h3>
        <label className="row">
          <input type="checkbox" checked={!!s.ai_studio?.autostart} disabled={s.ai_studio?.enabled === false}
            onChange={(e) => save({ ai_studio: { autostart: e.target.checked } })} />
          לפתוח את הסטודיו AI יחד עם האולפן (גם כשלא נכנסים למסך שלו)
        </label>
        <label className="row">
          <input type="checkbox" checked={s.ai_studio?.enabled !== false}
            onChange={(e) => save({ ai_studio: { enabled: e.target.checked } })} />
          להפעיל את הסטודיו AI (ai-video-agent) אוטומטית כשפותחים את המסך ״🎨 סטודיו AI״
        </label>
        <p className="muted" style={{ fontSize: 12 }}>״כבה שרת״ מכבה גם אותו. השניים מתחלפים בתורות על הזיכרון, כך שלא ירנדרו באותו זמן.</p>
      </div>
      </>}
      {sec === "disk" && <DiskCleanup />}
      {sec === "phone" && <PhoneAccess />}
      {sec === "auto" && <>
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
            <option value="h3">MiniMax H3 (וידאו עם סאונד, מקומי, LoRA)</option>
            <option value="mlx">MLX (סטילס → אנימטיק)</option>
            <option value="demo">דמו (בדיקת המערכת בלבד, מסומן DEMO)</option>
          </select>
        </div>
      </div>
      </>}
      {sec === "engines" && <>
      <GuidePanel s={s} save={save} />
      <div className="panel">
        <h3>ComfyUI ברקע — בלי חלון Terminal</h3>
        <label className="row">
          <input type="checkbox" checked={s.comfyui?.autostart !== false}
            onChange={(e) => save({ comfyui: { autostart: e.target.checked } })} />
          להפעיל את ComfyUI אוטומטית ברקע כשהאולפן צריך אותו, ולכבות אותו יחד עם האולפן
        </label>
        <div className="row" style={{ flexWrap: "wrap" }}>
          <span>מצב: {cl ? (cl.running ? "פועל" + (cl.started_by_studio ? " (הופעל על ידי האולפן)" : "") : "כבוי") : "…"}</span>
          {cl && !cl.running && <button className="small" onClick={() => run(api.post("/api/comfyui/start", {}), "מפעיל ברקע…").then(() => setTimeout(loadCl, 4000))}>הפעל עכשיו</button>}
          {cl?.started_by_studio && <button className="small" onClick={() => run(api.post("/api/comfyui/stop", {}), "נכבה").then(() => setTimeout(loadCl, 2000))}>כבה (לפנות זיכרון)</button>}
        </div>
        <label className="row" style={{ flexWrap: "wrap" }}>
          תיקיית ComfyUI:
          <input dir="ltr" style={{ width: 320 }} defaultValue={s.comfyui?.dir || ""} placeholder={cl?.candidates?.[0] || "/Users/…/ComfyUI"}
            onBlur={(e) => e.target.value.trim() !== (s.comfyui?.dir || "") && save({ comfyui: { dir: e.target.value.trim(), python: "" } })} />
          <span className="muted" style={{ fontSize: 12 }}>ריק = נמצא לבד ({cl?.candidates?.join(", ") || "לא נמצא"}){s.comfyui?.python ? " · python: " + s.comfyui.python : ""}</span>
        </label>
        <p className="muted">ההודעות של ComfyUI נשמרות ב־studio-data/logs/comfyui.log. האולפן לא מתקין ולא משנה דבר בתיקיית ComfyUI.</p>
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
      </>}
      {sec === "disk" && <div className="panel">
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
      </div>}
      {sec === "privacy" && <div className="panel">
        <h3>אבטחה ופרטיות</h3>
        <ul>
          <li>השרת מאזין רק ל־127.0.0.1 — לא נגיש מהרשת.</li>
          <li>סשן מקומי + בדיקת Origin/Host: דפי אינטרנט אחרים לא יכולים לשלוח פקודות.</li>
          <li>אין טלמטריה, אין העלאת מדיה, אין shell חופשי או sudo. רק כלים מאושרים עם ארגומנטים מובנים.</li>
          <li>כל פעולת כלי נרשמת ביומן (בלי מפתחות).</li>
        </ul>
      </div>}
      {sec === "privacy" && <CloudPanel />}
      {sec === "lora" && <LoraPanel />}
    </div>
  );
}
