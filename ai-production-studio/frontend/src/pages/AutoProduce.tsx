import React, { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { run, toast } from "../ui";
import { setCurrentPid } from "./Home";
import { NowRunning, ProductionsList, dur as hm } from "./Productions";
import { LoraLink } from "./LoraPanel";
import PhotoVideo from "./PhotoVideo";

// One box → finished film. The idea (and any attached files) goes to the producer as the same "produce from
// scratch" command the chat understands, so the run follows the studio's own rules — nothing is bypassed.

const DURATIONS = [5, 10, 15, 20, 30, 60];
const ASPECTS: [string, string][] = [
  ["16:9", "16:9 — מסך רחב (יוטיוב)"],
  ["9:16", "9:16 — לאורך (רילס / טיקטוק)"],
  ["1:1", "1:1 — ריבוע"],
  ["4:5", "4:5 — פיד אינסטגרם"],
];
const AUTO: [string, string] = ["auto", "🤖 הסוכן יחליט לפי מה שכתבת"];
const ROLES: Record<string, [string, string][]> = {
  image: [
    AUTO,
    ["character", "דמות / אדם — שייראה אותו דבר בכל השוטים"],
    ["object", "מוצר / חפץ — שיופיע כמו בתמונה"],
    ["location", "מקום — הסרט יצולם במקום כזה"],
    ["style", "סגנון ואווירה — צבעים ותאורה"],
  ],
  audio: [["song", "שיר / מוזיקה — הקליפ ייבנה לפי האורך והקצב"]],
  video: [
    AUTO,
    ["reference", "סרטון השראה — תעשה משהו כמוהו (אותו קצב ומראה, תוכן חדש)"],
    ["footage", "חומר גלם — הסרט ייערך מהסרטונים שלך"],
  ],
  lora: [["lora", "LoRA — האולפן יזהה לאיזה מודל הוא ויפעיל אותו בהפקה"]],
};
const KIND_ICON: Record<string, string> = { image: "🖼️", audio: "🎵", video: "🎥", lora: "🧩" };
// a phone may hand over a file without a type: the extension decides then
const kindOf = (f: File) => {
  if (/\.safetensors$/i.test(f.name)) return "lora";
  const t = f.type || "";
  if (t.startsWith("image/") || (!t && /\.(jpe?g|png|webp|heic|heif|gif|bmp|tiff?)$/i.test(f.name))) return "image";
  if (t.startsWith("audio/") || (!t && /\.(mp3|m4a|wav|aac|flac|ogg)$/i.test(f.name))) return "audio";
  if (t.startsWith("video/") || (!t && /\.(mp4|mov|m4v|webm|mkv)$/i.test(f.name))) return "video";
  return "";
};

// A small JPEG of a picked picture, made in the browser (it also reads iPhone HEIC photos): it goes only to the
// local vision model for "improve my idea", not as the production's file.
export async function smallJpeg(f: File, max = 1024): Promise<string> {
  const url = URL.createObjectURL(f);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const k = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight));
    const c = document.createElement("canvas");
    c.width = Math.round(img.naturalWidth * k);
    c.height = Math.round(img.naturalHeight * k);
    c.getContext("2d")!.drawImage(img, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.85);
  } finally {
    URL.revokeObjectURL(url);
  }
}

function Thumb({ file }: { file: File }) {
  const [u, setU] = useState("");
  useEffect(() => {
    const x = URL.createObjectURL(file);
    setU(x);
    return () => URL.revokeObjectURL(x);
  }, [file]);
  return u ? <img className="att-thumb" src={u} alt="" /> : null;
}

type Att = { file: File; kind: string; role: string };

// The AI studio's own creations, to attach one here (read-only: a picked file is copied into the project)
function AiGallery({ onPick, onClose }: { onPick: (f: File) => void; onClose: () => void }) {
  const [g, setG] = useState<any>(null);
  const [getting, setGetting] = useState("");
  useEffect(() => { api.get("/api/aistudio/gallery?limit=120").then(setG).catch((e) => setG({ ok: false, he: String(e), items: [] })); }, []);
  const src = (n: string) => `/api/aistudio/gallery/file?name=${encodeURIComponent(n)}`;
  const pick = async (it: any) => {
    setGetting(it.name);
    try {
      const r = await fetch(src(it.name), { credentials: "same-origin" });
      if (!r.ok) throw new Error("הקובץ לא נפתח");
      const b = await r.blob();
      onPick(new File([b], it.name.split("/").pop(), { type: b.type || (it.kind === "video" ? "video/mp4" : "image/png") }));
      onClose();
    } catch (e: any) {
      toast(e?.message || String(e), "err");
    } finally {
      setGetting("");
    }
  };
  return (
    <div className="ai-gallery">
      <div className="row">
        <b>🎨 היצירות שלך מהסטודיו AI</b>
        <span className="spacer" />
        <button className="small ghost" onClick={onClose}>✕ סגור</button>
      </div>
      {!g && <div className="muted">טוען…</div>}
      {g && !g.ok && <div className="muted">{g.he}</div>}
      {g?.ok && !g.items.length && <div className="muted">אין עדיין תמונות או סרטונים בסטודיו AI.</div>}
      <div className="ai-grid">
        {g?.items?.map((it: any) => (
          <button key={it.name} className="ai-item" disabled={!!getting} onClick={() => pick(it)} title={it.name}>
            {it.kind === "image" ? <img src={src(it.name)} alt="" loading="lazy" />
              : <video src={src(it.name)} preload="metadata" muted />}
            <span className="cap">{getting === it.name ? "מצרף…" : (it.kind === "video" ? "🎥 " : "") + new Date(it.mtime * 1000).toLocaleDateString("he-IL", { day: "numeric", month: "short" })}</span>
          </button>
        ))}
      </div>
      {g?.total > g?.items?.length && <div className="muted small-t">מוצגות {g.items.length} האחרונות מתוך {g.total}</div>}
    </div>
  );
}

export default function AutoProduce({ projects, onChanged }: { projects: any[]; onChanged: () => void }) {
  const [idea, setIdea] = useState("");
  // 0 / "": the agent decides from what the user wrote
  const [dur, setDur] = useState(0);
  const [aspect, setAspect] = useState("");
  const [target, setTarget] = useState("new");
  const [atts, setAtts] = useState<Att[]>([]);
  const [caps, setCaps] = useState(false);
  const [draft, setDraft] = useState(false);
  const [sketch, setSketch] = useState(false);   // a hidden choice must not stop a run: off unless picked now
  const [fullQ, setFullQ] = useState(false);   // a short clip goes quick unless the user asks for every stage
  const [mine, setMine] = useState("");      // the user's own wording, before "improve"
  const [added, setAdded] = useState<string[]>([]);
  const [improving, setImproving] = useState(false);
  const [ideas, setIdeas] = useState<string[]>([]);
  // 🔞 adult mode: fictional AI-invented adults only, never together with an attached picture
  const [adult, setAdult] = useState(false);
  const hasPic = atts.some((a) => a.kind === "image");
  useEffect(() => { if (hasPic && adult) { setAdult(false); toast("מצב מבוגרים כבה: הוא לא עובד עם תמונה מצורפת"); } }, [hasPic]);
  const toggleAdult = () => {
    if (adult) return setAdult(false);
    if (hasPic) return toast("מצב מבוגרים עובד רק בלי תמונה מצורפת", "err");
    if (localStorage.getItem("studio.adultOk") !== "1") {
      const ok = window.confirm("מצב מבוגרים 🔞\n\nאני מעל גיל 18 ומשתמש בזה רק ליצירה חוקית עם דמויות בדיוניות שנוצרות " +
        "מהדמיון, כולן מבוגרות. בלי אנשים אמיתיים ובלי תמונות של אנשים.\n\nלאשר?");
      if (!ok) return;
      localStorage.setItem("studio.adultOk", "1");
    }
    setAdult(true);
  };
  const improve = async () => {
    const pics = adult ? [] : atts.filter((a) => a.kind === "image").slice(0, 2);
    if (!idea.trim() && !pics.length) return;
    setImproving(true);
    try {
      const images: string[] = [];
      for (const a of pics) {
        try { images.push(await smallJpeg(a.file)); } catch { /* a picture the browser cannot read: text only */ }
      }
      const r: any = await api.post("/api/improve-idea", { text: idea, aspect: aspect || "16:9",
        duration: hasSong || !dur ? null : dur, images, adult });
      if (!r.ok) return toast(r.he, "err");
      if (r.note) toast(r.note);
      setMine(idea);
      setIdea(r.idea);
      setAdded(r.added || []);
      setIdeas(r.ideas || []);
    } catch (e: any) {
      toast(e?.message || String(e), "err");
    } finally {
      setImproving(false);
    }
  };
  const [busy, setBusy] = useState("");
  const [loraBusy, setLoraBusy] = useState(false);
  const [linkLoras, setLinkLoras] = useState<any[]>([]);   // a LoRA from a link is still downloading: it joins this run
  const [over, setOver] = useState(false);
  const [songSec, setSongSec] = useState(0);
  const [est, setEst] = useState<any>(null);
  const [listKey, setListKey] = useState(0);
  const fileIn = useRef<HTMLInputElement>(null);

  const [showGallery, setShowGallery] = useState(false);
  const add = (files: FileList | File[] | null) => {
    const next = [...atts];
    for (const f of Array.from(files || [])) {
      const k = kindOf(f);
      if (!k) {
        toast(`״${f.name}״ — סוג קובץ לא נתמך. אפשר תמונה, סרטון, קובץ שמע או LoRA (‎.safetensors‎).`, "err");
        continue;
      }
      next.push({ file: f, kind: k, role: ROLES[k][0][0] });
    }
    setAtts(next);
  };
  const hasSong = atts.some((a) => a.kind === "audio");
  // the song's length, read by the browser from the file itself (nothing is uploaded for this)
  const songFile = atts.find((a) => a.kind === "audio")?.file;
  useEffect(() => {
    setSongSec(0);
    if (!songFile) return;
    const url = URL.createObjectURL(songFile);
    const au = new Audio();
    au.preload = "metadata";
    au.onloadedmetadata = () => { if (isFinite(au.duration)) setSongSec(au.duration); URL.revokeObjectURL(url); };
    au.onerror = () => URL.revokeObjectURL(url);
    au.src = url;
  }, [songFile]);
  // about how long it would take, from the times measured on this computer
  const length = hasSong ? songSec : dur || 10;
  useEffect(() => {
    if (!length) { setEst(null); return; }
    const t = setTimeout(() => {
      api.get(`/api/estimate?duration=${Math.round(length)}&draft=${draft ? 1 : 0}&song=${hasSong ? 1 : 0}&full=${fullQ || sketch ? 1 : 0}`)
        .then(setEst).catch(() => setEst(null));
    }, 400);
    return () => clearTimeout(t);
  }, [length, draft, hasSong, fullQ, sketch]);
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
      // 🔞 the planning agents and prompt writers of this production may write adult content (local models only)
      if (adult && !(await run(api.post(`/api/projects/${p}/adult`, { on: true })))) return;
      if (linkLoras.length) await api.post(`/api/projects/${p}/loras/attach`, { ids: linkLoras.map((l) => l.id) }).catch(() => {});
      const ids: string[] = [];
      for (let i = 0; i < atts.length; i++) {
        setBusy(`מעלה קובץ ${i + 1} מתוך ${atts.length}…`);
        const r: any = await run(api.upload(p, atts[i].file, atts[i].role));
        if (!r) return;
        if (r.lora) {
          // a LoRA is not a media file: it joins the library and this production, and is not sent as an asset
          if (r.lora.ok) toast("🧩 " + r.lora.he);
          else toast(`״${atts[i].file.name}״: ${r.lora.he} אפשר לבחור מודל במסך ״הגדרות״ ← LoRA.`, "err");
          continue;
        }
        ids.push(r.asset_id);
      }
      setBusy("שולח למפיק…");
      // what the user left open (length, format, the files' roles) the agent decides from their words
      const len = hasSong ? "קליפ באורך השיר" : dur ? `קליפ של ${dur} שניות` : "";
      const head = `${len}${aspect ? ` ב־${aspect}` : ""}`;
      const cmd = `תפיק לי מאפס ${head ? head + (text ? " על " : "") : ""}${text || (head ? "" : "קליפ")}${hasFootage ? " מהחומר שהעליתי" : ""}${hasRef ? " בסגנון של סרטון ההשראה" : ""}${caps ? " עם כתוביות מילה־מילה" : ""}${draft ? " במצב טיוטה" : ""}${sketch && !hasFootage ? " עם סקיצה לאישור" : ""}${fullQ ? " באיכות מלאה" : ""}`;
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
      setLinkLoras([]);
      setDraft(false);
      onChanged();
      setTimeout(() => setListKey((k) => k + 1), 1500);
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="hero">
      <NowRunning />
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
          <button className="small" onClick={improve}
            disabled={(!idea.trim() && !atts.some((a) => a.kind === "image")) || improving || !!busy}
            title="הופך משפט קצר לתיאור מפורט: מי, איפה, אור, מצלמה ואווירה. אם צירפת תמונה, המודל המקומי מסתכל עליה. אפשר לערוך לפני שמפיקים.">
            {improving ? <><span className="spinner" /> משפר… (עד דקה)</>
              : atts.some((a) => a.kind === "image") ? "✨ שפר לי את הרעיון לפי התמונה" : "✨ שפר לי את הרעיון"}
          </button>
          <button className={`small ${adult ? "" : "ghost"}`} onClick={toggleAdult} aria-pressed={adult}
            disabled={improving || !!busy}
            title="דמויות בדיוניות מבוגרות בלבד, בלי תמונה מצורפת ובלי אנשים אמיתיים">
            🔞 מצב מבוגרים{adult ? ": פועל" : ""}
          </button>
          {mine && !improving && (
            <button className="small ghost" onClick={() => { setIdea(mine); setMine(""); setAdded([]); }}>
              ↩ חזרה לניסוח שלי
            </button>
          )}
          {added.length > 0 && !improving && <span className="hint">הוספתי: {added.join(" · ")}</span>}
        </div>
        {ideas.length > 0 && !improving && (
          <div className="idea-chips" aria-label="רעיונות נוספים">
            <span className="hint">💡 עוד כיוונים לפי התמונה (לחיצה מחליפה את הטקסט):</span>
            {ideas.map((x, i) => (
              <button key={i} className="small ghost idea-chip" onClick={() => setIdea(x)}>{x}</button>
            ))}
          </div>
        )}
        <label className="step-lb">2. לצרף משהו? (לא חובה)</label>
        <div className="attach" onClick={() => fileIn.current?.click()} role="button" tabIndex={0}>
          📎 גרור לכאן או לחץ כדי לצרף <b>תמונה</b> (דמות, מוצר, מקום, סגנון), <b>שיר או מוזיקה</b>, <b>סרטון שאתה אוהב</b> (נעשה משהו כמוהו), <b>סרטונים שלך</b>, או קובץ <b>LoRA</b>
          <input
            ref={fileIn}
            type="file"
            multiple
            accept="image/*,audio/*,video/*,.safetensors"
            style={{ display: "none" }}
            onChange={(e) => {
              add(e.target.files);
              e.target.value = "";
            }}
          />
        </div>
        {atts.length > 0 && (
          <div className="att-list">
            <div className="hint">הקבצים מצורפים ויעלו לאולפן כשתלחץ על כפתור ההפקה.</div>
            {atts.map((a, i) => (
              <div key={i} className="att">
                {a.kind === "image" ? <Thumb file={a.file} /> : <span>{KIND_ICON[a.kind]}</span>}
                <span className="nm">✓ צורף: {a.file.name}</span>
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
        <div className="row" style={{ justifyContent: "center" }}>
          <button className="small ghost" onClick={() => setShowGallery(!showGallery)} disabled={!!busy}>
            🎨 או לבחור מהיצירות שלך בסטודיו AI
          </button>
        </div>
        <LoraLink onBusy={setLoraBusy} onDone={(it) => it?.id && setLinkLoras((x) => [...x, it])} />
        {linkLoras.length > 0 && (
          <div className="hint">🧩 ישמש בהפקה הזו: {linkLoras.map((l) => l.name).join(", ")}</div>
        )}
        {showGallery && <AiGallery onPick={(f) => add([f])} onClose={() => setShowGallery(false)} />}
        <details className="hero-more">
        <summary>⚙️ להחליט בעצמי (לא חובה: הסוכן בוחר אורך, פורמט, LoRA ותפקיד לכל קובץ לפי מה שכתבת)</summary>
        <div className="hero-opts">
          <label>
            אורך
            <select value={dur} onChange={(e) => setDur(Number(e.target.value))} disabled={!!busy || hasSong}>
              <option value={0}>🤖 הסוכן יחליט</option>
              {DURATIONS.map((d) => (
                <option key={d} value={d}>{d} שניות</option>
              ))}
            </select>
            {hasSong && <span className="hint">האורך ייקבע לפי השיר</span>}
          </label>
          <label>
            פורמט
            <select value={aspect} onChange={(e) => setAspect(e.target.value)} disabled={!!busy}>
              <option value="">🤖 הסוכן יחליט</option>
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
        <label className="row caps-opt">
          <input type="checkbox" checked={sketch} disabled={!!busy}
            onChange={(e) => { setSketch(e.target.checked); localStorage.setItem("auto_sketch", e.target.checked ? "1" : "0"); }} />
          <span>
            🧊 תראה לי סקיצה אפורה לפני הרינדור — מצלמה, מיקום ותזמון של כל שוט, לתיקון ואישור
            <span className="hint"> · תיקון בסקיצה לא עולה זמן רינדור</span>
          </span>
        </label>
        {(est?.quick || fullQ) && (
          <label className="row caps-opt">
            <input type="checkbox" checked={fullQ} disabled={!!busy} onChange={(e) => setFullQ(e.target.checked)} />
            <span>
              🎨 באיכות מלאה — עיצוב דמות ותמונת פתיחה לכל שוט, עם בדיקה שהדמות זהה בכל השוטים
              <span className="hint"> · לוקח הרבה יותר זמן</span>
            </span>
          </label>
        )}
        </details>
        {est?.ok && (
          <div className="estimate">
            ⏱️ זמן משוער: <b>{hm(est.sec)}</b>
            <span className="hint">
              {" "}· {hasSong && songSec ? `שיר של ${hm(songSec)}, ` : ""}בערך {est.shots} שוטים × {hm(est.per_shot)} לשוט
              {!est.measured && " · הערכה ראשונית, תתדייק אחרי ההפקות הראשונות"}
            </span>
            {est.quick && (
              <span className="hint"> · ⚡ סרטון קצר: מצב מהיר, ישר לצילום בלי הכנת תמונות לוק</span>
            )}
            {!draft && est.draft_sec && est.draft_sec < est.sec * 0.8 && (
              <span className="hint"> · ⚡ במצב טיוטה: בערך <b>{hm(est.draft_sec)}</b></span>
            )}
          </div>
        )}
        <button className="go" onClick={start} disabled={!!busy || loraBusy || (!idea.trim() && !atts.length)}>
          {busy || (loraBusy && "מחכה שה־LoRA יסיים לרדת…") || "🎬 תפיק — מההתחלה ועד קובץ מוגמר"}
        </button>
        <div className="hint center">
          אפשר לסגור את הדפדפן באמצע — ההפקה ממשיכה לבד. כל הפקה אפשר לבטל בכל רגע.
        </div>
      </div>
      <h3 className="section-title">ההפקות האחרונות</h3>
      <PhotoVideo onChanged={() => { onChanged(); setListKey((k) => k + 1); }} />
      <ProductionsList key={listKey} limit={3} compact />
    </div>
  );
}
