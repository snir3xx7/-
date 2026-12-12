import React, { useRef, useState } from "react";
import { api } from "../api";
import { run, toast } from "../ui";
import { setCurrentPid } from "./Home";
import { ProductionsList } from "./Productions";

// One box → finished film. The idea (and any attached files) goes to the producer as the same "produce from
// scratch" command the chat understands, so the run follows the studio's own rules — nothing is bypassed.

const DURATIONS = [5, 10, 15, 20, 30, 60];
const ASPECTS: [string, string][] = [
  ["16:9", "16:9 — מסך רחב (יוטיוב)"],
  ["9:16", "9:16 — לאורך (רילס / טיקטוק)"],
  ["1:1", "1:1 — ריבוע"],
  ["4:5", "4:5 — פיד אינסטגרם"],
];
const ROLES: Record<string, [string, string][]> = {
  image: [
    ["character", "דמות / אדם — שייראה אותו דבר בכל השוטים"],
    ["object", "מוצר / חפץ — שיופיע כמו בתמונה"],
    ["location", "מקום — הסרט יצולם במקום כזה"],
    ["style", "סגנון ואווירה — צבעים ותאורה"],
  ],
  audio: [["song", "שיר / מוזיקה — הקליפ ייבנה לפי האורך והקצב"]],
  video: [
    ["reference", "סרטון השראה — תעשה משהו כמוהו (אותו קצב ומראה, תוכן חדש)"],
    ["footage", "חומר גלם — הסרט ייערך מהסרטונים שלך"],
  ],
};
const KIND_ICON: Record<string, string> = { image: "🖼️", audio: "🎵", video: "🎥" };
const kindOf = (f: File) =>
  f.type.startsWith("image/") ? "image" : f.type.startsWith("audio/") ? "audio" : f.type.startsWith("video/") ? "video" : "";

type Att = { file: File; kind: string; role: string };

export default function AutoProduce({ projects, onChanged }: { projects: any[]; onChanged: () => void }) {
  const [idea, setIdea] = useState("");
  const [dur, setDur] = useState(10);
  const [aspect, setAspect] = useState("16:9");
  const [target, setTarget] = useState("new");
  const [atts, setAtts] = useState<Att[]>([]);
  const [caps, setCaps] = useState(false);
  const [draft, setDraft] = useState(false);
  const [mine, setMine] = useState("");      // the user's own wording, before "improve"
  const [added, setAdded] = useState<string[]>([]);
  const [improving, setImproving] = useState(false);
  const improve = async () => {
    if (!idea.trim()) return;
    setImproving(true);
    try {
      const r: any = await api.post("/api/improve-idea", { text: idea, aspect, duration: hasSong ? null : dur });
      if (!r.ok) return toast(r.he, "err");
      setMine(idea);
      setIdea(r.idea);
      setAdded(r.added || []);
    } catch (e: any) {
      toast(e?.message || String(e), "err");
    } finally {
      setImproving(false);
    }
  };
  const [busy, setBusy] = useState("");
  const [over, setOver] = useState(false);
  const [listKey, setListKey] = useState(0);
  const fileIn = useRef<HTMLInputElement>(null);

  const add = (files: FileList | null) => {
    const next = [...atts];
    for (const f of Array.from(files || [])) {
      const k = kindOf(f);
      if (!k) {
        toast(`״${f.name}״ — סוג קובץ לא נתמך. אפשר תמונה, סרטון או קובץ שמע.`, "err");
        continue;
      }
      next.push({ file: f, kind: k, role: ROLES[k][0][0] });
      if (k === "audio") setDraft(true); // a whole song is many shots: a fast draft first is the sensible default
    }
    setAtts(next);
  };
  const hasSong = atts.some((a) => a.kind === "audio");
  const hasFootage = atts.some((a) => a.kind === "video" && a.role === "footage");
  const hasRef = atts.some((a) => a.kind === "video" && a.role === "reference");

  const start = async () => {
    const text = idea.trim();
    if (!text && !atts.length) return;
    setBusy("מכין…");
    try {
      const st = await api.get("/api/settings");
      if (!st.video_engine) {
        // the user asked for full automation: "ask me" would stop the run at the first step
        await api.patch("/api/settings", { video_engine: "auto" });
        window.dispatchEvent(new Event("studio:settings"));
      }
      let p = target;
      if (target === "new") {
        const made = await run(api.post("/api/projects", { name: (text || atts[0].file.name).slice(0, 48) }));
        if (!made) return;
        p = made.id;
      }
      setCurrentPid(p);
      const ids: string[] = [];
      for (let i = 0; i < atts.length; i++) {
        setBusy(`מעלה קובץ ${i + 1} מתוך ${atts.length}…`);
        const r: any = await run(api.upload(p, atts[i].file, atts[i].role));
        if (!r) return;
        ids.push(r.asset_id);
      }
      setBusy("שולח למפיק…");
      const len = hasSong ? "קליפ באורך השיר" : `קליפ של ${dur} שניות`;
      const cmd = `תפיק לי מאפס ${len} ב־${aspect}${text ? ` על ${text}` : ""}${hasFootage ? " מהחומר שהעליתי" : ""}${hasRef ? " בסגנון של סרטון ההשראה" : ""}${caps ? " עם כתוביות מילה־מילה" : ""}${draft ? " במצב טיוטה" : ""}`;
      // planning runs inside this request and can take minutes; progress shows in the list below by itself
      api
        .post(`/api/projects/${p}/chat`, { text: cmd, asset_ids: ids })
        .then((r: any) => {
          if (r?.text && /^לא התחלתי|צריך מנוע|לא מצאתי/.test(r.text)) toast(r.text, "err");
        })
        .catch(() => {})
        .finally(() => setListKey((k) => k + 1));
      toast("ההפקה התחילה — אפשר לעקוב כאן למטה, או לסגור את הדפדפן: היא ממשיכה לבד");
      setIdea("");
      setMine("");
      setAdded([]);
      setAtts([]);
      setDraft(false);
      onChanged();
      setTimeout(() => setListKey((k) => k + 1), 1500);
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="hero">
      <div className="hero-title">
        <h1>🎬 מה נפיק היום?</h1>
        <p>כותבים רעיון, מצרפים תמונה או שיר אם רוצים, ולוחצים ״תפיק״. האולפן עושה את השאר, וסוכן בקרה בודק כל שלב מול מה שביקשת.</p>
      </div>
      <div
        className={`hero-card ${over ? "over" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          add(e.dataTransfer.files);
        }}
      >
        <label className="step-lb">1. מה רוצים לראות?</label>
        <textarea
          aria-label="מה להפיק"
          className="hero-input"
          placeholder="למשל: ספל קפה חם על שולחן עץ ליד חלון, אור בוקר, אדים עולים לאט, מצלמה מתקרבת לאט, ריאליסטי"
          value={idea}
          onChange={(e) => setIdea(e.target.value)}
          disabled={!!busy || improving}
        />
        <div className="row improve-row">
          <button className="small" onClick={improve} disabled={!idea.trim() || improving || !!busy}
            title="הופך משפט קצר לתיאור מפורט: מי, איפה, אור, מצלמה ואווירה. אפשר לערוך לפני שמפיקים.">
            {improving ? <><span className="spinner" /> משפר… (עד דקה)</> : "✨ שפר לי את הרעיון"}
          </button>
          {mine && !improving && (
            <button className="small ghost" onClick={() => { setIdea(mine); setMine(""); setAdded([]); }}>
              ↩ חזרה לניסוח שלי
            </button>
          )}
          {added.length > 0 && !improving && <span className="hint">הוספתי: {added.join(" · ")}</span>}
        </div>
        <label className="step-lb">2. לצרף משהו? (לא חובה)</label>
        <div className="attach" onClick={() => fileIn.current?.click()} role="button" tabIndex={0}>
          📎 גרור לכאן או לחץ כדי לצרף <b>תמונה</b> (דמות, מוצר, מקום, סגנון), <b>שיר או מוזיקה</b>, <b>סרטון שאתה אוהב</b> (נעשה משהו כמוהו), או <b>סרטונים שלך</b>
          <input
            ref={fileIn}
            type="file"
            multiple
            accept="image/*,audio/*,video/*"
            style={{ display: "none" }}
            onChange={(e) => {
              add(e.target.files);
              e.target.value = "";
            }}
          />
        </div>
        {atts.length > 0 && (
          <div className="att-list">
            {atts.map((a, i) => (
              <div key={i} className="att">
                <span>{KIND_ICON[a.kind]}</span>
                <span className="nm">{a.file.name}</span>
                <select
                  value={a.role}
                  aria-label="תפקיד הקובץ"
                  onChange={(e) => setAtts(atts.map((x, j) => (j === i ? { ...x, role: e.target.value } : x)))}
                >
                  {ROLES[a.kind].map(([v, l]) => (
                    <option key={v} value={v}>{l}</option>
                  ))}
                </select>
                <button className="ghost" title="הסר" onClick={() => setAtts(atts.filter((_, j) => j !== i))}>
                  ✕
                </button>
              </div>
            ))}
          </div>
        )}
        <label className="step-lb">3. אורך ופורמט</label>
        <div className="hero-opts">
          <label>
            אורך
            <select value={dur} onChange={(e) => setDur(Number(e.target.value))} disabled={!!busy || hasSong}>
              {DURATIONS.map((d) => (
                <option key={d} value={d}>{d} שניות</option>
              ))}
            </select>
            {hasSong && <span className="hint">האורך ייקבע לפי השיר</span>}
          </label>
          <label>
            פורמט
            <select value={aspect} onChange={(e) => setAspect(e.target.value)} disabled={!!busy}>
              {ASPECTS.map(([v, l]) => (
                <option key={v} value={v}>{l}</option>
              ))}
            </select>
          </label>
          <label>
            שמירה
            <select value={target} onChange={(e) => setTarget(e.target.value)} disabled={!!busy}>
              <option value="new">פרויקט חדש (מומלץ)</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>בתוך: {p.name}</option>
              ))}
            </select>
          </label>
        </div>
        <label className="row caps-opt">
          <input type="checkbox" checked={caps} onChange={(e) => setCaps(e.target.checked)} disabled={!!busy} />
          <span>
            💬 כתוביות מילה־מילה (כמו בטיקטוק) — מהשיר או מהדיבור בסרט
            <span className="hint"> · המילה שנשמעת עכשיו מודגשת בצהוב</span>
          </span>
        </label>
        <label className="row caps-opt">
          <input type="checkbox" checked={draft} onChange={(e) => setDraft(e.target.checked)} disabled={!!busy} />
          <span>
            ⚡ טיוטה מהירה קודם — כל הסרט במנוע המהיר, ואז תסמן את השוטים שאהבת והם ייוצרו באיכות גבוהה
            <span className="hint"> · מומלץ לשיר שלם: חוסך שעות</span>
          </span>
        </label>
        <button className="go" onClick={start} disabled={!!busy || (!idea.trim() && !atts.length)}>
          {busy || "🎬 תפיק — מההתחלה ועד קובץ מוגמר"}
        </button>
        <div className="hint center">
          אפשר לסגור את הדפדפן באמצע — ההפקה ממשיכה לבד. כל הפקה אפשר לבטל בכל רגע.
        </div>
      </div>
      <h3 className="section-title">ההפקות האחרונות</h3>
      <ProductionsList key={listKey} limit={3} compact />
    </div>
  );
}
