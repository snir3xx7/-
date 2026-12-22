import React, { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Modal, run, toast } from "./ui";

const ROLES = [
  { v: "auto", l: "זיהוי אוטומטי" },
  { v: "object", l: "רפרנס חפץ" },
  { v: "character", l: "רפרנס דמות" },
  { v: "lighting", l: "רפרנס תאורה" },
  { v: "style", l: "רפרנס סגנון/צבע" },
  { v: "location", l: "רפרנס לוקיישן" },
  { v: "song", l: "שיר / פסקול" },
  { v: "vo", l: "קריינות" },
  { v: "sfx", l: "אפקט קול" },
  { v: "footage", l: "חומר וידאו" },
];

export function UploadZone({
  pid,
  onDone,
  compact,
  onUploaded,
}: {
  pid: string;
  onDone: () => void;
  compact?: boolean;
  onUploaded?: (ids: string[]) => void;
}) {
  const [over, setOver] = useState(false);
  const [role, setRole] = useState("auto");
  const [busy, setBusy] = useState("");
  const inp = useRef<HTMLInputElement>(null);
  const send = async (files: FileList | File[]) => {
    const ids: string[] = [];
    const list = Array.from(files);
    for (const [i, f] of list.entries()) {
      setBusy(`מעלה ${f.name}${list.length > 1 ? ` (${i + 1} מתוך ${list.length})` : ""}…`);
      const r: any = await run(api.upload(pid, f, role), onUploaded ? undefined : `הועלה: ${f.name}`);
      if (!r) break;
      if (r.asset_id) ids.push(r.asset_id);
    }
    setBusy("");
    if (onUploaded && ids.length) onUploaded(ids);
    onDone();
  };
  return (
    <div
      className={`drop ${over ? "over" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        send(e.dataTransfer.files);
      }}
    >
      <div className="row" style={{ justifyContent: "center" }}>
        <span>{busy || (compact ? "גרור לכאן סרטונים, שיר, תמונות או מסמך — המפיק יעביר לסוכן המתאים" : "גרור תמונות, וידאו, שיר או אודיו לכאן — או")}</span>
        <button className="small" onClick={() => inp.current?.click()}>
          בחר קבצים
        </button>
        <select aria-label="סוג הקובץ" value={role} onChange={(e) => setRole(e.target.value)}>
          {ROLES.map((r) => (
            <option key={r.v} value={r.v}>
              {r.l}
            </option>
          ))}
        </select>
        <input ref={inp} type="file" multiple hidden onChange={(e) => e.target.files && send(e.target.files)} />
      </div>
    </div>
  );
}

export function ProduceDialog({ pid, onClose, preset }: { pid: string; onClose: () => void; preset?: string }) {
  const [engines, setEngines] = useState<any>({});
  const [doc, setDoc] = useState<any>(null);
  const [engine, setEngine] = useState(preset || "");
  const [mode, setMode] = useState("concept_test_roughcut");
  const [wfs, setWfs] = useState<any[]>([]);
  const [wf, setWf] = useState("");
  useEffect(() => {
    api.get("/api/engines").then(setEngines);
    api.get(`/api/projects/${pid}`).then((d) => {
      setDoc(d);
      setMode(d.approval_mode || "concept_test_roughcut");
      setWf(d.workflow_id || "");
    });
    api.get("/api/workflows").then(setWfs);
  }, [pid]);
  const start = async () => {
    await run(api.patch(`/api/projects/${pid}`, { section: "approval_mode", value: mode }));
    const r = await run(api.post(`/api/projects/${pid}/produce`, { engine, workflow_id: wf || null }), "ההפקה התחילה");
    if (r) {
      onClose();
      location.hash = `#/p/${pid}/production`;
    }
  };
  const hasFootage = doc?.assets?.some((a: any) => a.type === "video" && a.origin === "upload");
  return (
    <Modal title="הפק סרט מוגמר" onClose={onClose}>
      <p className="muted">
        זרימה: תכנון → לוח שוטים → חומרי גלם → בקרת איכות → עריכה → אישור → מיקס, רנדר ובדיקת קובץ → מסירה.
      </p>
      <h3>מנוע לחומרי הגלם</h3>
      <div className="col">
        {Object.entries(engines).map(([k, e]: any) => {
          const disabled = k === "footage" && !hasFootage;
          return (
            <label key={k} className="row" style={{ opacity: disabled ? 0.5 : 1 }}>
              <input type="radio" name="engine" disabled={disabled} checked={engine === k} onChange={() => setEngine(k)} />
              <b>{e.label}</b>
              <span className="muted">— {e.proves_he}</span>
              {disabled && <span className="muted">(לא הועלה חומר וידאו)</span>}
            </label>
          );
        })}
      </div>
      {engine === "comfyui" && (
        <div className="field">
          <label>Workflow</label>
          <select value={wf} onChange={(e) => setWf(e.target.value)}>
            <option value="">— בחר —</option>
            {wfs
              .filter((w) => w.format === "api")
              .map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name}
                </option>
              ))}
          </select>
        </div>
      )}
      {engine === "demo" && (
        <div className="demo-note">
          נכסי דמו הם וידאו סינתטי עם הכיתוב DEMO. הם מוכיחים את התכנון, העריכה, המיקס והייצוא — לא יצירת וידאו במודל.
        </div>
      )}
      <h3>מצב אישורים</h3>
      <div className="col">
        {[
          ["milestones", "אישור בכל אבן דרך"],
          ["concept_test_roughcut", "אישור קונספט וטייק מבחן, ואז רק אישור עריכה גסה (ברירת מחדל)"],
          ["auto", "אוטומטי בתוך התקציב המאושר (עדיין מבקש אישור תקציב, התקנות, ענן וגישה למחשב)"],
        ].map(([k, l]) => (
          <label key={k} className="row">
            <input type="radio" name="mode" checked={mode === k} onChange={() => setMode(k)} /> {l}
          </label>
        ))}
      </div>
      <div className="row" style={{ marginTop: 12 }}>
        <button className="primary" disabled={!engine || (engine === "comfyui" && !wf)} onClick={start}>
          התחל הפקה
        </button>
        <button onClick={onClose}>ביטול</button>
      </div>
    </Modal>
  );
}

const AGENT_HE: Record<string, string> = {
  video_analyst: "מנתח הווידאו",
  sound_editor: "עורך הסאונד",
  ref_analyst: "מחלקת הרפרנסים",
  qc: "סוכן הבקרה",
  transcriber: "המתמלל",
  screenwriter: "התסריטאי",
  film_editor: "העורך",
};

// a long file path in a message is shown as its file name (the full path stays in the project's files)
const shortPaths = (t: string) =>
  (t || "").replace(/(?:[\w.\-~]+\/){2,}([\w.\-]+\.(?:mp4|mov|m4v|png|jpe?g|webp|wav|mp3|m4a|srt|ass|json|otio|fcpxml|edl|zip))/gi, "$1");

export default function Chat({ pid, onChanged, llm }: { pid: string; onChanged?: () => void; llm?: any }) {
  const [msgs, setMsgs] = useState<any[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [produce, setProduce] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const load = async () => {
    const m = await api.get(`/api/projects/${pid}/messages`);
    setMsgs((old) => (old.length === m.length && old[old.length - 1]?.id === m[m.length - 1]?.id ? old : m));
  };
  useEffect(() => {
    load();
    // the producer also writes on its own (progress, results), so keep the conversation fresh
    const t = setInterval(() => {
      if (document.visibilityState === "visible") load().catch(() => {});
    }, 4000);
    return () => clearInterval(t);
  }, [pid]);
  useEffect(() => {
    box.current?.scrollTo(0, box.current.scrollHeight);
  }, [msgs.length]);
  const send = async (t: string, assetIds: string[] = []) => {
    if (!t.trim() && !assetIds.length) return;
    setBusy(true);
    setMsgs((m) => [...m, { id: "tmp", role: "user", text: t || "📎 קבצים", meta: {} }]);
    setText("");
    await run(api.post(`/api/projects/${pid}/chat`, { text: t, asset_ids: assetIds }));
    await load();
    setBusy(false);
    onChanged?.();
  };
  const action = async (m: any, a: any) => {
    if (a.kind === "tab") location.hash = `#/p/${pid}/${a.tab}`;
    if (a.kind === "produce") setProduce(a.engine);
    if (a.kind === "say") send(a.text);
    if (a.kind === "apply_proposal") {
      const r = await run(api.post(`/api/projects/${pid}/messages/${m.id}/apply`), "הוחל ונשמר");
      if (r) {
        load();
        onChanged?.();
      }
    }
    if (a.kind === "plan_template") {
      await run(api.post(`/api/projects/${pid}/plan`, { text: "", force_template: true }), "תוכנן בתבנית (מסומן)");
      onChanged?.();
    }
  };
  const quick = [
    "תכנן קליפ של 20 שניות ב־16:9 מתמונות הרפרנס שלי",
    "הפק סרט מוגמר",
    "הפק מזה קליפ מלא",
    "נתח את השיר",
    "מצא את הרגעים הכי טובים",
    "נתח את הוידאו",
    "אנימטיק",
  ];
  return (
    <div className="chat panel">
      {!llm?.available && (
        <div className="mode-banner">
          <span title="המפיק מבין בקשות מוגדרות, ותוצרים מסומנים ״תבנית״ ולא כתוצר של מודל. אפשר לחבר מודל במסך ״הגדרות״.">
            מצב ידני: אין מודל שיחה מחובר ⓘ
          </span>
        </div>
      )}
      <div className="msgs" ref={box} aria-live="polite">
        {msgs.length === 0 && <div className="muted">כתוב למפיק הראשי מה אתה רוצה להפיק.</div>}
        {msgs.map((m, i) => (
          <div key={m.id + "-" + i} className={`msg ${m.role}`}>
            <div className="who">
              {m.role === "user" ? "אתה" : "מפיק ראשי"}
              {m.role !== "user" && m.meta?.agents?.length > 0
                ? " ← " + m.meta.agents.map((x: string) => AGENT_HE[x] || x).join(", ")
                : ""}
              {m.meta?.kind === "progress" ? " · עדכון" : ""}
              {m.meta?.mode === "rules" && m.role !== "user" ? " · כללים/תבניות" : ""}
              {m.meta?.mode === "llm" && m.role !== "user" ? " · מודל מקומי" : ""}
            </div>
            {shortPaths(m.text)}
            {m.meta?.actions?.length > 0 && (
              <div className="row" style={{ marginTop: 6 }}>
                {m.meta.actions.map((a: any, k: number) => (
                  <button
                    key={k}
                    className="small"
                    title={a.note}
                    disabled={a.kind === "apply_proposal" && m.meta.applied}
                    onClick={() => action(m, a)}
                  >
                    {a.kind === "apply_proposal" && m.meta.applied ? "הוחל ✓" : a.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
        {busy && <div className="msg producer muted">המפיק עובד…</div>}
      </div>
      <div className="quick">
        {quick.map((q) => (
          <button key={q} onClick={() => (q === "הפק סרט מוגמר" ? setProduce("") : send(q))} disabled={busy}>
            {q}
          </button>
        ))}
      </div>
      <UploadZone
        pid={pid}
        compact
        onDone={() => onChanged?.()}
        onUploaded={(ids) => send(text, ids)}
      />
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          send(text);
        }}
      >
        <textarea
          aria-label="הודעה למפיק"
          rows={2}
          className="grow"
          value={text}
          placeholder="למשל: תשנה רק את שוט 3 — קלוז אפ מלמטה, תאורת לילה"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send(text);
            }
          }}
        />
        <button className="primary" disabled={busy || !text.trim()}>
          שלח
        </button>
      </form>
      {produce !== null && <ProduceDialog pid={pid} preset={produce} onClose={() => setProduce(null)} />}
    </div>
  );
}
