import React, { useEffect, useRef, useState } from "react";
import { api, dataUrl, fileUrl } from "../api";
import { run, toast } from "../ui";
import BehindScenes from "./BehindScenes";

// One photo -> a short vertical video. The server cuts two 9:16 frames from the photo itself and the usual
// producer renders, checks, edits and exports them; this card only shows the real state of each step.

const KEY = "studio.photoVideo.pid";
const SHOT_HE: Record<string, string> = {
  waiting: "ממתין", queued: "בתור", running: "מרנדר…", checking: "בודק איכות", done: "מוכן ✅", failed: "נכשל ❌",
};
const STEP_ICON: Record<string, string> = { done: "✅", active: "⏳", waiting: "⏸", failed: "❌", skipped: "⏭", pending: "·" };
const side = (b: number[]) => {
  const c = (b[0] + b[2]) / 2;
  return c < 0.38 ? "משמאל" : c > 0.62 ? "מימין" : "באמצע";
};

const ENGINES = [
  { id: "", label: "אוטומטי", hint: "האולפן בוחר מנוע שמחובר (קודם Wan ב־ComfyUI, אחר כך H3 או LTX)." },
  { id: "ltx", label: "⚡ מהיר (LTX)", hint: "טיוטה מהירה: במדידות על המק בערך 6 דקות לשוט." },
  { id: "comfyui", label: "🎞 איכותי (Wan)", hint: "Wan 2.2 דרך ComfyUI: במדידות על המק בערך 17 דקות לשוט." },
];

export default function PhotoVideo({ onChanged }: { onChanged: () => void }) {
  const [pid, setPid] = useState<string>(() => localStorage.getItem(KEY) || "");
  const [chk, setChk] = useState<any>(null);
  const [st, setSt] = useState<any>(null);
  const [person, setPerson] = useState<number | null>(null);
  const [prompt, setPrompt] = useState("");
  const [ideas, setIdeas] = useState<string[]>([]);
  const [thinking, setThinking] = useState(false);
  const [engine, setEngine] = useState("");   // "" = the studio picks; "ltx" = fast; "comfyui" = Wan, slower
  const [busy, setBusy] = useState("");
  // optional parts: fast draft (LTX first, upgrade a shot to Wan) and a new camera angle for S02
  const [opts, setOpts] = useState<any>(null);
  const [draft, setDraft] = useState(false);
  const [angles, setAngles] = useState(true);
  const fileIn = useRef<HTMLInputElement>(null);

  const ideaFromPhoto = async () => {
    if (!pid || !chk?.asset_id) return;
    setThinking(true);
    try {
      const r: any = await api.post(`/api/projects/${pid}/photo-video/idea`, { asset_id: chk.asset_id, text: prompt });
      if (!r.ok) return toast(r.he || "לא הצלחתי לשפר", "err");
      if (r.note) toast(r.note);
      if (r.idea) setPrompt(r.idea);
      setIdeas(r.ideas || []);
    } catch (e: any) {
      toast(e?.message || "לא הצלחתי לשפר", "err");
    } finally {
      setThinking(false);
    }
  };

  useEffect(() => {
    api.get("/api/photo-video/options").then(setOpts).catch(() => setOpts(null));
  }, [pid]);

  // the run survives a refresh: the project id is kept, the state always comes from the server
  useEffect(() => {
    if (!pid) return;
    let stop = false;
    const tick = () =>
      api.get(`/api/projects/${pid}/photo-video`).then((s: any) => {
        if (stop) return;
        setSt(s);
        if (s.check && !chk) setChk(s.check);
      }).catch(() => { if (!stop) { localStorage.removeItem(KEY); setPid(""); } });
    tick();
    const t = setInterval(tick, 3000);
    return () => { stop = true; clearInterval(t); };
  }, [pid]);

  const pick = async (f?: File | null) => {
    if (!f) return;
    if (!f.type.startsWith("image/")) return toast("צריך קובץ תמונה", "err");
    setBusy("מעלה את התמונה…");
    try {
      const p: any = await run(api.post("/api/projects", { name: "סרטון מתמונה" }));
      if (!p) return;
      const up: any = await run(api.upload(p.id, f, "character"));
      if (!up?.asset_id) return;
      setBusy("בודק את התמונה: גודל, חדות וכמה אנשים יש בה…");
      const c: any = await run(api.post(`/api/projects/${p.id}/photo-video/check`, { asset_id: up.asset_id }));
      if (!c) return;
      localStorage.setItem(KEY, p.id);
      setPerson(c.people?.length === 1 ? 0 : null);
      setChk(c);
      setSt(null);
      setPid(p.id);
      onChanged();
    } finally {
      setBusy("");
    }
  };

  const start = async () => {
    if (!pid || !chk) return;
    setBusy("מכין את השוטים…");
    try {
      const r = await run(api.post(`/api/projects/${pid}/photo-video`, {
        asset_id: chk.asset_id, person: chk.need_pick ? person : null, prompt,
        engine: draft ? null : engine || null, draft, angles: angles && !!opts?.angles?.available,
      }));
      if (r) { setSt(r); toast("התחלנו. אפשר לסגור את הדפדפן: ההפקה ממשיכה לבד"); onChanged(); }
    } finally {
      setBusy("");
    }
  };

  const redo = async (sid: string) => {
    const r = await run(api.post(`/api/projects/${pid}/photo-video/redo/${sid}`, {}));
    if (r) { setSt(r); toast(`${sid} נוצר מחדש. השוט השני נשאר כמו שהוא`); }
  };

  const [fixing, setFixing] = useState<{ sid: string; start: number; end: number } | null>(null);
  const fix = async () => {
    if (!fixing) return;
    const r = await run(api.post(`/api/projects/${pid}/photo-video/fix/${fixing.sid}`,
      { start: fixing.start, end: fixing.end }));
    if (r) { setSt(r); toast(`מתקן רק את ${fixing.start}–${fixing.end} שניות ב־${fixing.sid}`); setFixing(null); }
  };

  const upgrade = async (sid: string) => {
    const r = await run(api.post(`/api/projects/${pid}/photo-video/upgrade/${sid}`, {}));
    if (r) { setSt(r); toast(`${sid} נוצר עכשיו ב־Wan מאותה תמונת פתיחה. הטיוטה נשמרת`); }
  };

  const keep = async (sid: string) => {
    const r = await run(api.post(`/api/projects/${pid}/photo-video/keep/${sid}`, {}));
    if (r) { setSt(r); toast(`${sid} נשאר כמו שהוא`); }
  };

  const reset = () => {
    localStorage.removeItem(KEY);
    setPid(""); setChk(null); setSt(null); setPerson(null); setPrompt(""); setEngine(""); setDraft(false);
  };

  const started = !!(st && st.shots && st.shots.length);

  return (
    <div className="hero-card photo-video">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2 style={{ margin: 0 }}>📸 תמונה אחת ← סרטון</h2>
        {pid && <button className="small ghost" onClick={reset} disabled={!!busy}>תמונה חדשה</button>}
      </div>
      <p className="hint">מעלים תמונה של אדם, ומקבלים סרטון אנכי קצר (9:16, כ־10 שניות) משני שוטים: תקריב וזווית רחבה יותר. הפנים נלקחות מהתמונה עצמה.</p>

      {!pid && (
        <div className="attach" role="button" tabIndex={0} onClick={() => fileIn.current?.click()}
          onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files?.[0]); }}>
          {busy ? <><span className="spinner" /> {busy}</> : <>📷 גרור לכאן תמונה או לחץ כדי לבחור</>}
          <input ref={fileIn} type="file" accept="image/*" style={{ display: "none" }}
            onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
        </div>
      )}

      {pid && chk && !started && (
        <>
          {(chk.warnings || []).map((w: string, i: number) => <div key={i} className="hint warn">⚠️ {w}</div>)}
          {chk.need_pick && (
            <div>
              <label className="step-lb">יש בתמונה כמה אנשים. מי יופיע בסרטון?</label>
              <div className="row">
                {chk.people.map((p: any, i: number) => (
                  <button key={i} className={`small ${person === i ? "" : "ghost"}`} onClick={() => setPerson(i)}>
                    {person === i ? "✓ " : ""}אדם {i + 1} ({side(p.box)}){p.who ? ` · ${p.who}` : ""}
                  </button>
                ))}
              </div>
            </div>
          )}
          <label className="step-lb">מה יקרה בסרטון? (לא חובה)</label>
          <textarea className="hero-input" style={{ minHeight: 60 }} value={prompt} onChange={(e) => setPrompt(e.target.value)}
            placeholder="למשל: מחייכת למצלמה ברוח קלה" disabled={!!busy} aria-label="תיאור לסרטון" />
          <div className="row">
            <button className="small" onClick={ideaFromPhoto} disabled={thinking || !!busy || !chk?.asset_id}
              title="המודל המקומי מסתכל על התמונה ומציע מה יקרה בסרטון, ועוד שלושה כיוונים.">
              {thinking ? <><span className="spinner" /> מסתכל על התמונה… (עד דקה)</> : "✨ שפר לי רעיון לפי התמונה"}
            </button>
          </div>
          {ideas.length > 0 && !thinking && (
            <div className="idea-chips" aria-label="רעיונות נוספים">
              <span className="hint">💡 עוד כיוונים (לחיצה מחליפה את הטקסט):</span>
              {ideas.map((x, i) => (
                <button key={i} className="small ghost idea-chip" onClick={() => setPrompt(x)}>{x}</button>
              ))}
            </div>
          )}
          <label className="step-lb">מהירות</label>
          <label className="row pv-opt" title={opts?.draft ? "" : "צריך גם LTX מחובר וגם Wan 2.2 ב־ComfyUI"}>
            <input type="checkbox" checked={draft} disabled={!!busy || !opts?.draft}
              onChange={(e) => setDraft(e.target.checked)} aria-label="טיוטה מהירה" />
            <span>⚡ טיוטה מהירה (LTX), ואחר כך לשדרג ל־Wan רק את השוטים שאהבת</span>
          </label>
          {!opts?.draft && <div className="hint">טיוטה מהירה צריכה גם LTX מחובר וגם Wan 2.2 ב־ComfyUI.</div>}
          {!draft && (
            <>
              <div className="row pv-engine" role="radiogroup" aria-label="מהירות">
                {ENGINES.map((e) => (
                  <button key={e.id} role="radio" aria-checked={engine === e.id} className={`small ${engine === e.id ? "" : "ghost"}`}
                    onClick={() => setEngine(e.id)} disabled={!!busy} title={e.hint}>
                    {engine === e.id ? "✓ " : ""}{e.label}
                  </button>
                ))}
              </div>
              <div className="hint">{ENGINES.find((e) => e.id === engine)?.hint}</div>
            </>
          )}
          {opts?.angles?.available ? (
            <label className="row pv-opt">
              <input type="checkbox" checked={angles} disabled={!!busy}
                onChange={(e) => setAngles(e.target.checked)} aria-label="זווית חדשה לשוט השני" />
              <span>🎥 זווית מצלמה חדשה ל־S02 ({[opts.new_angles.lora_name, ...(opts.new_angles.video_lora_names || [])].filter(Boolean).join(", ")})
                <span className="hint"> · התמונה החדשה נבדקת מול התמונה שלך, ואם הדמיון נמוך נשאר החיתוך</span></span>
            </label>
          ) : opts?.angles?.why ? <div className="hint">🎥 {opts.new_angles.why}</div> : null}
          <div className="row" style={{ justifyContent: "center" }}>
            <button onClick={start} disabled={!!busy || (chk.need_pick && person === null)}>
              {busy ? <><span className="spinner" /> {busy}</> : "🎬 צור סרטון"}
            </button>
          </div>
        </>
      )}

      {started && (
        <>
          {st.note && <div className="hint warn">⚠️ {st.note}</div>}
          <div className="pv-steps" aria-label="שלבי ההפקה">
            {(st.steps || []).filter((x: any) => x.status !== "skipped").map((x: any) => (
              <span key={x.key} className={`pv-step ${x.status}`} title={x.detail || ""}>
                {STEP_ICON[x.status] || "·"} {x.label}
              </span>
            ))}
          </div>
          {st.halted && <div className="hint warn">⏹ {st.halted}</div>}
          <div className="pv-shots">
            {st.shots.map((s: any) => (
              <div key={s.id} className="pv-shot" data-shot={s.id}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <b>{s.id} · {s.title}</b>
                  <span className={`badge ${s.status}`}>{SHOT_HE[s.status] || s.status}</span>
                </div>
                {s.take ? (
                  <video src={fileUrl(pid, s.take)} controls muted loop playsInline />
                ) : s.frame ? (
                  <img src={fileUrl(pid, s.frame)} alt={`תמונת פתיחה ${s.id}`} />
                ) : null}
                {s.engine && <div className="hint">{s.engine === "ltx" ? "⚡ טיוטה (LTX)" : s.engine === "comfyui" ? "🎞 Wan 2.2" : s.engine}</div>}
                {s.new_angle && (s.new_angle.used
                  ? <div className="hint">🎥 זווית חדשה ({s.new_angle.lora}) · דמיון {s.new_angle.score}/10</div>
                  : <div className="hint" title={s.new_angle.why}>🎥 נשאר החיתוך מהתמונה: {s.new_angle.why}</div>)}
                {s.attempts > 0 && <div className="hint">ניסיונות: {s.attempts}</div>}
                {s.identity && (s.identity.score != null
                  ? <div className={`hint ${s.identity.score < 6 ? "warn" : ""}`} title={s.identity.differences || ""}>
                      דמיון לתמונה: {s.identity.score}/10{s.identity.score < 6 ? " · כדאי ליצור שוב או להחליף תמונה" : ""}
                    </div>
                  : <div className="hint">דמיון לתמונה לא נבדק: {s.identity.why}</div>)}
                {s.error && s.status === "failed" && <div className="hint warn">{s.error}</div>}
                {!st.active && (s.status === "failed" || s.status === "done") && (
                  <button className="small ghost" onClick={() => redo(s.id)}>↻ צור את השוט הזה מחדש</button>
                )}
                {s.can_upgrade && (
                  <button className="small" data-upgrade={s.id} onClick={() => upgrade(s.id)}
                    title="אותה תמונת פתיחה, באיכות של Wan 2.2. הטיוטה נשמרת בפרויקט">🎞 שדרג ל־Wan</button>
                )}
              </div>
            ))}
          </div>
          <BehindScenes st={st} pid={pid} />
          {st.film && !st.active && st.shots.some((s: any) => s.issue) && (
            <div className="pv-issues" role="alert">
              <b>🕵️ הסוכן מצא משהו שכדאי לבדוק</b>
              {st.shots.filter((s: any) => s.issue).map((s: any) => (
                <div key={s.id} className="pv-issue" data-issue={s.id}>
                  <div>
                    <b>{s.id} · {s.title}:</b>{" "}
                    {s.issue.kind === "likeness" ? "הדמות פחות דומה לתמונה" : s.issue.kind === "auto"
                      ? "אף ניסיון לא עבר נקי, נבחר הטוב מביניהם" : "הערה קטנה של בודק האיכות"}
                    {s.issue.note && <div className="hint">{s.issue.note}</div>}
                  </div>
                  <div className="row" style={{ gap: 6 }}>
                    <button className="small" onClick={() => redo(s.id)}>↻ צור רק את השוט הזה מחדש</button>
                    {st.can_fix_segment && s.take_duration > 0.5 && (
                      <button className="small ghost" onClick={() => {
                        const d = s.take_duration, mid = Math.round(d * 5) / 10;
                        setFixing({ sid: s.id, start: Math.max(0, Math.round((mid - 0.5) * 10) / 10),
                                    end: Math.min(d, Math.round((mid + 0.5) * 10) / 10) });
                      }}>✂️ תקן רק קטע</button>
                    )}
                    <button className="small ghost" onClick={() => keep(s.id)}>✓ השאר כמו שהוא</button>
                  </div>
                  {fixing?.sid === s.id && (
                    <div className="pv-fix" data-fix={s.id}>
                      <span>לצייר מחדש רק משנייה</span>
                      <input type="number" min={0} max={s.take_duration} step={0.1} value={fixing?.start ?? 0}
                             aria-label="משנייה" onChange={(e) => { const v = Number(e.target.value); setFixing((f) => f && { ...f, start: v }); }} />
                      <span>עד שנייה</span>
                      <input type="number" min={0} max={s.take_duration} step={0.1} value={fixing?.end ?? 0}
                             aria-label="עד שנייה" onChange={(e) => { const v = Number(e.target.value); setFixing((f) => f && { ...f, end: v }); }} />
                      <span className="hint">(הטייק באורך {Number(s.take_duration).toFixed(1)} ש׳)</span>
                      <button className="small" onClick={fix} disabled={!fixing || !(fixing.end - fixing.start >= 0.3)}>✂️ תקן</button>
                      <button className="small ghost" onClick={() => setFixing(null)}>ביטול</button>
                    </div>
                  )}
                </div>
              ))}
              <div className="hint">יצירה מחדש מציירת רק את השוט הזה, ו״תקן רק קטע״ מצייר מחדש רק את השניות שבחרת. אחר כך הסרטון מורכב שוב. הטייק הקודם והסרטון הקודם נשמרים.</div>
            </div>
          )}
          {st.film ? (
            <div className="pv-film">
              <label className="step-lb">🎉 הסרטון מוכן</label>
              <video src={dataUrl(st.film.path)} poster={st.film.poster ? dataUrl(st.film.poster) : undefined} controls playsInline />
              <a className="button" href={dataUrl(st.film.path)} download>⬇️ הורדה</a>
            </div>
          ) : st.active ? (
            <div className="hint"><span className="spinner" /> עובד על זה{st.engine ? ` (${st.engine})` : ""}. אפשר לסגור את הדפדפן ולחזור אחר כך.</div>
          ) : null}
        </>
      )}
    </div>
  );
}
