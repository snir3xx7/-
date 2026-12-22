import React, { useEffect, useState } from "react";
import { api, fileUrl, when } from "../api";
import type { TabProps } from "../pages/Project";
import { Badge, Editable, Empty, Modal, run, Select, toast } from "../ui";

export const patchSection = (pid: string, section: string, value: any, label?: string) =>
  api.patch(`/api/projects/${pid}`, { section, value, label });
export const patchItem = (pid: string, coll: string, id: string, patch: any) =>
  api.patch(`/api/projects/${pid}/items/${coll}/${id}`, { patch });

export function SourceTag({ source }: { source?: string }) {
  if (!source) return null;
  if (source === "template") return <span className="badge b-template">נוצר מתבנית — ללא מודל</span>;
  if (source === "user") return <span className="badge">נערך ידנית</span>;
  return <span className="badge b-active">{source.replace("agent:", "סוכן: ")}</span>;
}

export function BriefTab({ pid, doc, reload }: TabProps) {
  const b = doc.brief;
  const save = (k: string) => async (v: string) => {
    let val: any = v;
    if (k === "fps" || k === "duration") {
      val = Number(v);
      if (!isFinite(val) || val <= 0) throw new Error("ערך מספרי לא חוקי");
    }
    if (k === "constraints" || k === "deliverables") val = v.split("\n").filter(Boolean);
    await patchSection(pid, "brief", { [k]: val }, `בריף: ${k}`);
    reload();
  };
  const f = (k: string, l: string, opts: any = {}) => (
    <div className="field">
      <label>{l}</label>
      <Editable value={Array.isArray(b[k]) ? b[k].join("\n") : b[k]} onSave={save(k)} {...opts} label={l} />
    </div>
  );
  return (
    <div className="grid2">
      <div className="panel">
        <div className="row">
          <h3>תקציר וקונספט</h3>
          <SourceTag source={b.source} />
        </div>
        {f("title", "כותרת")}
        {f("concept", "קונספט", { multiline: true })}
        {f("logline", "לוגליין")}
        {f("audience", "קהל")}
        {f("tone", "טון")}
        {f("schedule", "לוח עבודה")}
      </div>
      <div className="panel">
        <h3>פורמט</h3>
        <div className="field">
          <label>יחס מסך</label>
          <Select
            value={b.aspect}
            options={["16:9", "9:16", "1:1", "4:5", "2.39:1"]}
            label="יחס מסך"
            onChange={async (v) => {
              const map: any = { "16:9": "1920x1080", "9:16": "1080x1920", "1:1": "1080x1080", "4:5": "1080x1350", "2.39:1": "1920x804" };
              await run(patchSection(pid, "brief", { aspect: v, resolution: map[v] }));
              reload();
            }}
          />
        </div>
        {f("resolution", "רזולוציה", { dir: "ltr" })}
        {f("fps", "FPS", { type: "number" })}
        {f("duration", "אורך כולל (ש׳)", { type: "number" })}
        {f("constraints", "מגבלות (שורה לכל אחת)", { multiline: true })}
        {f("deliverables", "תוצרים", { multiline: true })}
        <div className="field">
          <label>משך מחושב</label>
          <span>
            {doc._timing.total} ש׳{" "}
            {doc._timing.issues.length ? (
              <Badge s="warn" kind="warn" />
            ) : (
              <span className="muted">— ללא פערים/חפיפות</span>
            )}
            {doc._timing.diff ? <span className="muted"> (הפרש מהיעד: {doc._timing.diff} ש׳)</span> : null}
          </span>
        </div>
      </div>
      <div className="panel">
        <h3>הנחות גלויות</h3>
        {(b.assumptions || []).length === 0 && <div className="muted">אין הנחות פתוחות.</div>}
        {(b.assumptions || []).map((a: any, i: number) => (
          <div key={i} className="row">
            • {typeof a === "string" ? a : a.text ?? Object.values(a).join(": ")}
            {a?.field && <span className="muted"> (ניתן לערוך בשדה {a.field})</span>}
          </div>
        ))}
      </div>
      <ContinuityPanel pid={pid} doc={doc} reload={reload} />
    </div>
  );
}

export function ContinuityPanel({ pid, doc, reload }: TabProps) {
  const [text, setText] = useState("");
  const items = doc.continuity || [];
  const save = async (next: any[]) => {
    await run(patchSection(pid, "continuity", next, "דגשי המשכיות"));
    reload();
  };
  return (
    <div className="panel">
      <h3>דגשים שאפשר לנעול</h3>
      <p className="muted">עקביות היא יעד שנבדק בתוצאה — לא הבטחה של המודל.</p>
      {items.map((k: any) => (
        <div key={k.id} className="row">
          <button
            className="small"
            aria-label={k.locked ? "בטל נעילה" : "נעל"}
            onClick={() => save(items.map((x: any) => (x.id === k.id ? { ...x, locked: !x.locked } : x)))}
          >
            {k.locked ? "🔒" : "🔓"}
          </button>
          <span className="grow">{k.text}</span>
          <button
            className="small danger"
            disabled={k.locked}
            onClick={() => save(items.filter((x: any) => x.id !== k.id))}
          >
            הסר
          </button>
        </div>
      ))}
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim()) save([...items, { id: "k" + Date.now(), text: text.trim(), locked: false }]).then(() => setText(""));
        }}
      >
        <input className="grow" aria-label="דגש חדש" placeholder="למשל: אותו לבוש בכל השוטים" value={text} onChange={(e) => setText(e.target.value)} />
        <button>הוסף</button>
      </form>
    </div>
  );
}

export function ScriptTab({ pid, doc, reload }: TabProps) {
  const s = doc.script;
  const save = (k: string) => async (v: string) => {
    await patchSection(pid, "script", { [k]: v }, `תסריט: ${k}`);
    reload();
  };
  return (
    <div className="panel">
      <div className="row">
        <h3>תסריט</h3>
        <SourceTag source={s.source} />
      </div>
      <div className="field">
        <label>מבנה</label>
        <Editable value={s.structure} onSave={save("structure")} label="מבנה" />
      </div>
      <div className="field">
        <label>טקסט / כרטיס סצנה</label>
        <Editable value={s.text} multiline onSave={save("text")} label="טקסט" />
      </div>
      <div className="field">
        <label>קריינות</label>
        <Editable value={s.narration} multiline onSave={save("narration")} label="קריינות" />
      </div>
      <div className="field">
        <label>דיאלוג</label>
        <Editable value={s.dialogue} multiline onSave={save("dialogue")} label="דיאלוג" />
      </div>
    </div>
  );
}

export function CharactersTab({ pid, doc, reload }: TabProps) {
  const refs = doc.references || [];
  const assets = Object.fromEntries((doc.assets || []).map((a: any) => [a.id, a]));
  const upd = async (id: string, patch: any) => {
    await run(patchItem(pid, "characters", id, patch));
    reload();
  };
  return (
    <div className="col">
      <div className="row">
        <button onClick={async () => { await run(api.post(`/api/projects/${pid}/items/characters`, { name: "דמות חדשה" })); reload(); }}>
          הוסף דמות / חפץ
        </button>
      </div>
      {doc.characters.length === 0 && <Empty>אין עדיין דמויות. בקש מהמפיק לתכנן, או הוסף ידנית.</Empty>}
      <div className="cards">
        {doc.characters.map((c: any) => (
          <div key={c.id} className={`panel ${c.locked ? "locked" : ""}`}>
            <div className="row">
              <h3 className="grow">{c.name}</h3>
              <SourceTag source={c.source} />
              <button className="small" onClick={() => upd(c.id, { locked: !c.locked })}>
                {c.locked ? "🔒 נעול" : "🔓 נעל"}
              </button>
            </div>
            {["name", "look", "wardrobe", "props"].map((k) => (
              <div className="field" key={k}>
                <label>{({ name: "שם", look: "מראה", wardrobe: "לבוש", props: "אביזרים" } as any)[k]}</label>
                <Editable value={c[k]} disabled={c.locked} onSave={(v) => upd(c.id, { [k]: v })} label={k} />
              </div>
            ))}
            <div className="field">
              <label>חייב להישאר קבוע</label>
              <Editable
                value={(c.constants || []).join(", ")}
                disabled={c.locked}
                onSave={(v) => upd(c.id, { constants: v.split(",").map((x) => x.trim()).filter(Boolean) })}
                label="קבועים"
              />
            </div>
            <div className="field">
              <label>רפרנסים</label>
              <div className="row">
                {refs.map((r: any) => (
                  <label key={r.id} className="chip">
                    <input
                      type="checkbox"
                      disabled={c.locked}
                      checked={(c.ref_ids || []).includes(r.id)}
                      onChange={(e) =>
                        upd(c.id, { ref_ids: e.target.checked ? [...(c.ref_ids || []), r.id] : c.ref_ids.filter((x: string) => x !== r.id) })
                      }
                    />
                    {assets[r.asset_id]?.thumb && <img src={fileUrl(pid, assets[r.asset_id].thumb)} style={{ width: 40, verticalAlign: "middle" }} alt="" />}
                    {r.role}
                  </label>
                ))}
              </div>
            </div>
            <div className="field">
              <label>מופיע בשוטים</label>
              <span>{(c.shots || []).join(", ") || "—"}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function ScenesTab({ pid, doc, reload }: TabProps) {
  const upd = async (id: string, patch: any) => {
    await run(patchItem(pid, "scenes", id, patch));
    reload();
  };
  const L: any = { title: "כותרת", location: "לוקיישן", time: "זמן", action: "מה קורה", emotion: "מטרה רגשית", sound: "סאונד", transition: "מעבר" };
  return (
    <div className="col">
      <div className="row">
        <button onClick={async () => { await run(api.post(`/api/projects/${pid}/items/scenes`, { title: "סצנה חדשה" })); reload(); }}>הוסף סצנה</button>
      </div>
      {doc.scenes.length === 0 && <Empty>אין סצנות עדיין.</Empty>}
      <div className="cards">
        {doc.scenes.map((s: any) => (
          <div key={s.id} className="panel">
            <div className="row">
              <h3 className="grow">כרטיס סצנה · {s.title}</h3>
              <SourceTag source={s.source} />
              <button className="small" onClick={() => upd(s.id, { locked: !s.locked })}>{s.locked ? "🔒" : "🔓"}</button>
            </div>
            {Object.keys(L).map((k) => (
              <div className="field" key={k}>
                <label>{L[k]}</label>
                <Editable value={s[k]} disabled={s.locked} onSave={(v) => upd(s.id, { [k]: v })} label={L[k]} />
              </div>
            ))}
            <div className="field">
              <label>שוטים</label>
              <span>{(s.shots || []).join(", ")}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function VersionsTab({ pid, doc, reload }: TabProps) {
  const [vs, setVs] = useState<any[]>([]);
  const [diff, setDiff] = useState<any>(null);
  const load = async () => setVs(await api.get(`/api/projects/${pid}/versions`));
  useEffect(() => {
    load();
  }, [pid, doc._version]);
  return (
    <div className="panel">
      <h3>היסטוריית גרסאות</h3>
      <p className="muted">כל שמירה (שלך, של המפיק או של סוכן) יוצרת גרסה. שחזור יוצר גרסה חדשה — שום דבר לא נמחק. קבצי מדיה נשמרים גם אחרי שחזור.</p>
      <table>
        <thead>
          <tr>
            <th>גרסה</th>
            <th>שינוי</th>
            <th>מי</th>
            <th>מתי</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {vs.map((v) => (
            <tr key={v.version}>
              <td>{v.version}</td>
              <td>{v.label}</td>
              <td>{v.author}</td>
              <td>{when(v.created)}</td>
              <td className="row">
                <button className="small" onClick={async () => setDiff({ v: v.version, ...(await api.get(`/api/projects/${pid}/versions/${v.version}`)) })}>
                  הבדלים
                </button>
                <button
                  className="small"
                  disabled={v.version === doc._version}
                  onClick={async () => {
                    if (!confirm(`לשחזר לגרסה ${v.version}? תיווצר גרסה חדשה.`)) return;
                    await run(api.post(`/api/projects/${pid}/versions/${v.version}/restore`), `שוחזר לגרסה ${v.version}`);
                    reload();
                    load();
                  }}
                >
                  שחזר
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {diff && (
        <Modal title={`גרסה ${diff.v} מול הנוכחית`} onClose={() => setDiff(null)}>
          {diff.diff_to_current.length === 0 ? <p>זהה לנוכחית.</p> : <ul>{diff.diff_to_current.map((d: string) => <li key={d}>{d}</li>)}</ul>}
        </Modal>
      )}
    </div>
  );
}
