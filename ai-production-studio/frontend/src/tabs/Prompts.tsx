import React, { useEffect, useState } from "react";
import { api, when } from "../api";
import type { TabProps } from "../pages/Project";
import { Editable, Empty, run, Select } from "../ui";
import { SourceTag } from "./Docs";

const PART_HE: Record<string, string> = {
  subject: "דמות/אובייקט",
  action: "פעולה",
  environment: "סביבה",
  composition: "קומפוזיציה",
  camera: "מצלמה",
  motion: "תנועה",
  lighting: "תאורה",
  color: "צבע",
  continuity: "המשכיות",
};

export default function PromptsTab({ pid, doc, reload }: TabProps) {
  const [sid, setSid] = useState(doc.shots[0]?.id || "");
  const [profiles, setProfiles] = useState<any>({});
  const [engines, setEngines] = useState<{ comfy: boolean; ltx: boolean; mlx: boolean }>({ comfy: false, ltx: false, mlx: false });
  useEffect(() => {
    api.get("/api/models/profiles").then(setProfiles);
    Promise.all([api.post("/api/connections/test/comfyui"), api.post("/api/connections/test/ltx"), api.post("/api/connections/test/mlx")]).then(([c, l, m]) =>
      setEngines({ comfy: !!c.ok, ltx: !!l.ok, mlx: !!m.ok })
    );
  }, []);
  const shot = doc.shots.find((s: any) => s.id === sid);
  if (!doc.shots.length) return <Empty>אין שוטים עדיין.</Empty>;
  const p = shot?.prompt;
  const prof = profiles[shot?.model_target || "generic-video"] || {};
  const gen = async (profile?: string, locked_words?: string[]) => {
    await run(api.post(`/api/projects/${pid}/shots/${sid}/prompt`, { profile, locked_words }), "הפרומפט עודכן");
    reload();
  };
  return (
    <div className="col">
      <div className="row">
        <label>
          שוט:{" "}
          <Select value={sid} label="שוט" options={doc.shots.map((s: any) => ({ v: s.id, l: `${s.id} — ${s.action}` }))} onChange={setSid} />
        </label>
        <label>
          מודל יעד:{" "}
          <Select
            value={shot?.model_target || "generic-video"}
            label="מודל יעד"
            disabled={shot?.locked}
            options={Object.entries(profiles).map(([k, v]: any) => ({ v: k, l: v.label }))}
            onChange={(v) => gen(v)}
          />
        </label>
        <button disabled={shot?.locked} onClick={() => gen()}>
          צור מחדש ממפרט השוט
        </button>
        <button onClick={async () => { await run(api.post(`/api/projects/${pid}/prompts/regenerate`), "כל הפרומפטים (שאינם נעולים) נוצרו מחדש"); reload(); }}>
          צור לכל השוטים
        </button>
        {shot?.locked && <span className="badge b-warn">השוט נעול</span>}
      </div>
      {!p ? (
        <Empty>אין פרומפט לשוט זה. לחץ ״צור מחדש ממפרט השוט״.</Empty>
      ) : (
        <>
          <div className="panel">
            <div className="row">
              <h3 className="grow">פרומפט ראשי · גרסה {p.version}</h3>
              <SourceTag source={p.source} />
            </div>
            <Editable
              multiline
              dir="ltr"
              value={p.main}
              disabled={shot.locked}
              label="פרומפט ראשי"
              onSave={async (v) => {
                await api.post(`/api/projects/${pid}/shots/${sid}/prompt/edit`, { main: v, reason: "עריכה ידנית" });
                reload();
              }}
            />
            <p>{p.explanation_he}</p>
            {p.reason_he && <p className="muted">נימוק לגרסה: {p.reason_he}</p>}
          </div>
          <div className="grid2">
            <div className="panel">
              <h3>פירוק</h3>
              <table>
                <tbody>
                  {Object.entries(p.parts || {}).map(([k, v]: any) => (
                    <tr key={k}>
                      <td>{PART_HE[k] || k}</td>
                      <td className="ltr">{v || <span className="muted">—</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="panel">
              <h3>פרמטרים לפי החיבור</h3>
              <p className="muted">מופיעים רק פרמטרים שהחיבור הנבחר תומך בהם.</p>
              {p.negative ? (
                <div>
                  <b>Negative:</b> <span className="ltr mono">{p.negative}</span>
                </div>
              ) : (
                <div className="muted">Negative Prompt — לא נתמך במודל זה</div>
              )}
              <div className="mono ltr">{JSON.stringify(p.params)}</div>
              {!prof.seed && <div className="muted">Seed — לא נתמך במודל זה</div>}
              {!prof.image_ref && <div className="muted">תמונת ייחוס — לא נתמכת במודל זה (שימוש טקסטואלי בלבד)</div>}
              <h3>מילים נעולות</h3>
              <Editable
                value={(p.locked_words || []).join(", ")}
                disabled={shot.locked}
                label="מילים נעולות"
                dir="ltr"
                onSave={(v) => gen(undefined, v.split(",").map((x) => x.trim()).filter(Boolean))}
              />
            </div>
          </div>
          <div className="panel">
            <h3>השוואת גרסאות</h3>
            <table>
              <thead>
                <tr><th>גרסה</th><th>טקסט</th><th>למה שונה</th></tr>
              </thead>
              <tbody>
                <tr>
                  <td>ראשית</td>
                  <td className="ltr mono">{p.main}</td>
                  <td>מפרט השוט במלואו</td>
                </tr>
                {(p.variants || []).map((v: any) => (
                  <tr key={v.name}>
                    <td>{v.name}</td>
                    <td className="ltr mono">{v.text}</td>
                    <td>{v.why_he}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="row" style={{ marginTop: 8 }}>
              <button
                disabled={!(engines.comfy || engines.ltx || engines.mlx) || shot.locked}
                title={engines.comfy || engines.ltx || engines.mlx ? "" : "נדרש מנוע רנדר מחובר (LTX, ComfyUI או MLX)"}
                onClick={async () => {
                  const r: any = await run(
                    api.post(`/api/projects/${pid}/shots/${sid}/action`, { action: "ab_test", engine: engines.ltx ? "ltx" : engines.comfy ? "comfyui" : "mlx", ab_variable: "prompt_variant" })
                  );
                  if (r) alert(r.note_he);
                }}
              >
                מבחן A/B (שינוי אחד, Seed קבוע)
              </button>
              {!(engines.comfy || engines.ltx || engines.mlx) && <span className="muted">מבחן A/B זמין רק כשיש רנדר עובד. לא מוכרזת גרסה ״הכי טובה״ בלי תוצאה שנבדקה.</span>}
            </div>
          </div>
          <div className="panel">
            <h3>היסטוריה ושחזור</h3>
            {(p.history || []).length === 0 && <div className="muted">אין גרסאות קודמות.</div>}
            {(p.history || [])
              .slice()
              .reverse()
              .map((h: any) => (
                <div key={h.version} className="row" style={{ borderBottom: "1px solid var(--line)", padding: 4 }}>
                  <b>v{h.version}</b>
                  <span className="muted">{when(h.created)} · {h.reason_he}</span>
                  <span className="ltr mono grow" style={{ fontSize: 11 }}>{h.main}</span>
                  <button className="small" disabled={shot.locked} onClick={async () => { await run(api.post(`/api/projects/${pid}/shots/${sid}/prompt/restore/${h.version}`), "שוחזר"); reload(); }}>
                    שחזר
                  </button>
                </div>
              ))}
          </div>
          {doc.prompt_qc && (
            <div className="panel">
              <h3>בקרת פרומפטים</h3>
              <p className="muted">{doc.prompt_qc.method_he}</p>
              <p>
                {doc.prompt_qc.passed}/{doc.prompt_qc.total} תואמים.
              </p>
              {doc.prompt_qc.issues.map((i: any) => (
                <div key={i.shot}>
                  {i.shot}: {i.problems.join("; ")}
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
