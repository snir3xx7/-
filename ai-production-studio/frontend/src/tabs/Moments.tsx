import React, { useEffect, useState } from "react";
import { api, ApiError, fileUrl } from "../api";
import { UploadZone } from "../Chat";
import type { TabProps } from "../pages/Project";
import { Empty, Modal, run, usePoll } from "../ui";

const PARTS: [string, string][] = [
  ["sharp", "חדות"],
  ["exposure", "חשיפה"],
  ["stability", "יציבות"],
  ["color", "צבע"],
];

const TRANSITIONS: [string, string][] = [
  ["auto", "אוטומטי (חיתוכים נקיים, מעבר רך בחלקים שקטים)"],
  ["soft", "דיזולב רך בין חלקי השיר"],
  ["flash", "הבזק לבן בכניסה לחלקים חזקים"],
  ["dip", "מעבר דרך שחור בין חלקים"],
  ["slide", "החלקה בין חלקים"],
  ["cut", "חיתוכים נקיים בלבד"],
];

function scoreClass(s: number) {
  return s >= 70 ? "b-pass" : s >= 45 ? "b-warn" : "b-fail";
}

export default function MomentsTab({ pid, doc, reload }: TabProps) {
  const vids = doc.assets.filter((a: any) => a.type === "video" && a.origin === "upload");
  const mo = doc.moments;
  const items: any[] = mo?.items || [];
  const [seg, setSeg] = useState(3);
  const [per, setPer] = useState(3);
  const [vision, setVision] = useState(false);
  const [llm, setLlm] = useState<any>(null);
  const [filter, setFilter] = useState("all");
  const [play, setPlay] = useState<any>(null);
  const [order, setOrder] = useState("source");
  const [trans, setTrans] = useState("soft");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.get("/api/session").then((s) => setLlm(s.llm));
  }, []);
  const [jobs, reloadJobs] = usePoll(() => api.get(`/api/jobs?project_id=${pid}`), 2000, [pid]);
  const scan = (jobs?.jobs || []).find((j: any) => j.type === "scan_moments");
  const scanning = scan && ["queued", "running"].includes(scan.status);
  useEffect(() => {
    if (scan?.status === "succeeded") reload();
  }, [scan?.status]);

  const music = doc.music || {};
  const songPending = music.asset_id && !music.analysis;
  const approved = items.filter((m) => m.status === "approved");
  const shown = items
    .filter((m) => filter === "all" || m.status === filter || (filter === "dup" && m.dup_of))
    .sort((a, b) => b.score - a.score);

  const startScan = async () => {
    const r = await run(api.post(`/api/projects/${pid}/moments/scan`, { seg_len: seg, per_video: per, use_vision: vision }),
      "הסריקה התחילה");
    if (r) reloadJobs();
  };
  const setStatus = async (ids: string[], status: string) => {
    await run(api.post(`/api/projects/${pid}/moments/status`, { ids, status }));
    reload();
  };
  const auto = async () => {
    const r: any = await run(api.post(`/api/projects/${pid}/moments/auto`, {}));
    if (r) {
      reload();
      alert(`אושרו ${r.approved} רגעים (מכוון ל־${r.wanted} לפי אורך השיר/הבריף, עד 2 מכל סרטון, בלי כפולים).`);
    }
  };
  const build = async (andProduce: boolean) => {
    setBusy(true);
    try {
      const body = { order, transition: trans, title };
      let r: any;
      try {
        r = await api.post(`/api/projects/${pid}/moments/board`, body);
      } catch (e: any) {
        if (e instanceof ApiError && e.status === 409 && e.message.includes("כבר יש שוטים")) {
          if (!confirm(e.message + "\n\nלהחליף?")) return;
          r = await api.post(`/api/projects/${pid}/moments/board`, { ...body, replace: true });
        } else throw e;
      }
      reload();
      let msg = `נבנה לוח של ${r.shots} שוטים, ${r.duration} ש׳, ${r.aspect}` +
        (r.vertical_sources ? ` (${r.vertical_sources} מהרגעים צולמו לאורך)` : "");
      if (r.issues?.length) msg += "\n" + r.issues.join("\n");
      if (andProduce) {
        await api.post(`/api/projects/${pid}/produce`, { engine: "footage" });
        location.hash = `#/p/${pid}/production`;
      }
      alert(msg);
    } catch (e: any) {
      alert(e.message || String(e));
    } finally {
      setBusy(false);
    }
  };

  if (!vids.length)
    return (
      <div className="col">
        <h3>רגעים — הקטעים הכי טובים מתוך הרבה סרטונים</h3>
        <Empty>
          עוד אין סרטונים. גרור לכאן את כל הסרטונים יחד ובחר בסוג "חומר וידאו". אחר כך: סריקה ← אישור רגעים ← קליפ.
        </Empty>
        <UploadZone pid={pid} onDone={reload} />
      </div>
    );

  return (
    <div className="col">
      <div className="panel">
        <h3>1. סריקה</h3>
        <p className="muted">
          {vids.length} סרטונים בפרויקט. כל סרטון מחולק לקטעים קצרים (בלי לחצות חיתוך), ולכל קטע ניתן ציון: חדות, חשיפה,
          יציבות, צבע והבהובים. מכל סרטון נשמרים המועמדים הטובים ביותר, וכפולים מסומנים.
        </p>
        <div className="row">
          <label>אורך קטע</label>
          <select value={seg} onChange={(e) => setSeg(+e.target.value)} aria-label="אורך קטע">
            {[2, 3, 4, 5, 6].map((x) => <option key={x} value={x}>{x} ש׳</option>)}
          </select>
          <label>מועמדים לכל סרטון</label>
          <select value={per} onChange={(e) => setPer(+e.target.value)} aria-label="מועמדים לכל סרטון">
            {[1, 2, 3, 4, 5].map((x) => <option key={x} value={x}>{x}</option>)}
          </select>
          <label className="row" style={{ opacity: llm?.available ? 1 : 0.5 }}>
            <input type="checkbox" checked={vision} disabled={!llm?.available} onChange={(e) => setVision(e.target.checked)} />
            דירוג חזותי במודל מקומי
          </label>
          {!llm?.available && <span className="muted">(אין מודל ראייה מחובר — הדירוג יהיה טכני בלבד. מחברים במסך ״חיבורים״)</span>}
          <span className="spacer" />
          <button className="primary" disabled={!!scanning} onClick={startScan}>
            {items.length ? "סרוק שוב" : "סרוק את כל הסרטונים"}
          </button>
        </div>
        {scan && (
          <div className="note" style={{ marginTop: 8 }}>
            <b>סריקה: {scan.status === "succeeded" ? "הסתיימה" : scan.status === "failed" ? "נכשלה" : scan.status === "cancelled" ? "בוטלה" : "רצה"}</b>
            {scan.result?.videos_total && scanning && <> · {scan.result.videos_done} מתוך {scan.result.videos_total} סרטונים</>}
            {scanning && <button className="small" style={{ marginInlineStart: 8 }} onClick={async () => { await run(api.post(`/api/jobs/${scan.id}/cancel`)); reloadJobs(); }}>עצור</button>}
            {scan.status === "failed" && <button className="small" style={{ marginInlineStart: 8 }} onClick={async () => { await run(api.post(`/api/jobs/${scan.id}/retry`)); reloadJobs(); }}>נסה שוב</button>}
            {(scanning || scan.status === "failed") && <pre className="log">{(scan.log || "").split("\n").slice(-8).join("\n")}</pre>}
            {scanning && <div className="muted">סרטונים שכבר נותחו לא ינותחו שוב, גם אם תסגור ותפתח את האולפן.</div>}
          </div>
        )}
      </div>

      {items.length > 0 && (
        <div className="panel">
          <h3>2. בחירה — {approved.length} מאושרים מתוך {items.length} מועמדים</h3>
          <div className="note">{mo.what_was_analyzed_he}</div>
          <div className="row" style={{ margin: "8px 0" }}>
            {[["all", "הכול"], ["approved", "מאושרים"], ["candidate", "ממתינים"], ["rejected", "נדחו"], ["dup", "כפולים"]].map(([k, l]) => (
              <button key={k} className={filter === k ? "primary small" : "small"} onClick={() => setFilter(k)}>{l}</button>
            ))}
            <span className="spacer" />
            <button onClick={auto}>בחר אוטומטית את הטובים</button>
            {approved.length > 0 && <button className="small" onClick={() => setStatus(approved.map((m) => m.id), "candidate")}>נקה בחירה</button>}
          </div>
          <div className="cards">
            {shown.map((m) => (
              <div key={m.id} className="panel" style={{ padding: 8, borderColor: m.status === "approved" ? "var(--ok)" : m.status === "rejected" ? "#5a2a2a" : undefined, opacity: m.status === "rejected" ? 0.55 : 1 }}>
                <img className="thumb" src={fileUrl(pid, m.thumb)} alt={`${m.filename} ${m.start}`} onClick={() => setPlay(m)} style={{ cursor: "pointer" }} />
                <div className="row" style={{ marginTop: 6 }}>
                  <span className={`badge ${scoreClass(m.score)}`}>ציון {Math.round(m.score)}</span>
                  <span className="mono" title={m.filename} style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: 150 }}>{m.filename}</span>
                  <span className="muted mono" dir="ltr">{m.start.toFixed(1)}–{m.end.toFixed(1)}s</span>
                </div>
                <div className="chips" style={{ margin: "4px 0" }}>
                  {PARTS.map(([k, l]) => <span key={k} className="chip">{l} {Math.round((m.parts?.[k] ?? 0) * 100)}</span>)}
                </div>
                <div className="muted" style={{ fontSize: 12 }}>{(m.notes_he || []).join(" · ")}</div>
                {m.vision && <div style={{ fontSize: 12 }}>מודל ראייה: {m.vision.score}/10 — {m.vision.why_he}</div>}
                {m.dup_of && <div className="badge b-warn">דומה מאוד לרגע אחר עם ציון גבוה יותר</div>}
                <div className="row" style={{ marginTop: 6 }}>
                  <button className={m.status === "approved" ? "primary small" : "small"} onClick={() => setStatus([m.id], m.status === "approved" ? "candidate" : "approved")}>✓ {m.status === "approved" ? "מאושר" : "אשר"}</button>
                  <button className="small danger" onClick={() => setStatus([m.id], m.status === "rejected" ? "candidate" : "rejected")}>✗ {m.status === "rejected" ? "בטל דחייה" : "דחה"}</button>
                  <button className="small" onClick={() => setPlay(m)}>▶ צפה</button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {items.length > 0 && (
        <div className="panel">
          <h3>3. קליפ מהרגעים המאושרים</h3>
          {songPending && (
            <div className="blocker">
              יש שיר בפרויקט שעוד לא נותח — צריך לנתח אותו כדי שהחיתוכים יתאימו לקצב.{" "}
              <button onClick={async () => { await run(api.post(`/api/projects/${pid}/music/analyze`, { asset_id: music.asset_id }), "מנתח את השיר"); reloadJobs(); }}>נתח את השיר</button>
            </div>
          )}
          {!music.asset_id && <p className="muted">טיפ: העלה שיר (סוג "שיר / פסקול") — הקליפ ייבנה לאורך השיר, והחיתוכים ייפלו קרוב לביטים. בלי שיר, האורך נקבע לפי הבריף.</p>}
          <div className="field"><label>כותרת בפתיחה (רשות)</label><input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="למשל: קיץ 2026" /></div>
          <div className="field"><label>סדר</label>
            <select value={order} onChange={(e) => setOrder(e.target.value)}>
              <option value="source">לפי סדר הסרטונים (שומר על רצף הזמן)</option>
              <option value="score">מהטוב ביותר</option>
            </select>
          </div>
          <div className="field"><label>מעברים</label>
            <select value={trans} onChange={(e) => setTrans(e.target.value)}>
              {TRANSITIONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <button disabled={busy || approved.length < 2 || songPending} onClick={() => build(false)}>בנה לוח שוטים ({approved.length} רגעים)</button>
            <button className="primary" disabled={busy || approved.length < 2 || songPending} onClick={() => build(true)}>בנה והפק קליפ</button>
            {approved.length < 2 && <span className="muted">אשר לפחות 2 רגעים</span>}
          </div>
          <p className="muted" style={{ marginTop: 6 }}>
            אחרי ההפקה אפשר לשנות כל דבר בטאב ״עריכה״: להזיז, לקצר, להחליף מעבר, להוסיף כיתוב. השיר נשאר כמו שהוא.
          </p>
        </div>
      )}

      {play && (
        <Modal title={`${play.filename} · ${play.start.toFixed(1)}–${play.end.toFixed(1)} ש׳`} onClose={() => setPlay(null)} wide>
          <video
            src={fileUrl(pid, (doc.assets.find((a: any) => a.id === play.asset_id) || {}).path) + `#t=${play.start},${play.end}`}
            controls
            autoPlay
            style={{ width: "100%", maxHeight: "70vh" }}
          />
          <p className="muted">אם הסרטון לא מתנגן (למשל HEVC מאייפון בדפדפן Firefox), זו מגבלה של הדפדפן — האולפן עצמו יודע לעבוד עם הקובץ. Safari או Chrome יציגו אותו.</p>
        </Modal>
      )}
    </div>
  );
}
