import CloudPanel from "./CloudPanel";
import React, { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, Blocker, run, toast } from "../ui";

function ProbeResult({ r }: { r: any }) {
  if (!r) return null;
  return (
    <div className="panel" style={{ marginTop: 6 }}>
      <b dir="ltr">{r.model}</b> {r.applied_he && <span className="muted"> — {r.applied_he}</span>}
      <table className="tbl">
        <tbody>
          {r.steps.map((st: any) => (
            <tr key={st.key}>
              <td>{st.ok === true ? "✓" : st.ok === false ? "✗" : "?"}</td>
              <td>{st.label}</td>
              <td className="muted">{st.detail}</td>
              <td className="muted" dir="ltr">{st.sec != null ? `${st.sec}s` : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {r.sample_shots?.length > 0 && (
        <details>
          <summary>3 השוטים שהמודל החזיר בבדיקה</summary>
          {r.sample_shots.map((x: any, i: number) => (
            <div key={i} className="muted">
              {i + 1}. {x.description} · <b>{x.shot_type}</b> · <span dir="ltr">{x.prompt}</span>
            </div>
          ))}
        </details>
      )}
    </div>
  );
}

function WorkflowPanel() {
  const [wfs, setWfs] = useState<any[]>([]);
  const [sel, setSel] = useState<any>(null);
  const [val, setVal] = useState<any>(null);
  const load = async () => setWfs(await api.get("/api/workflows"));
  useEffect(() => {
    load();
  }, []);
  const importFile = async (f: File) => {
    let json: any;
    try {
      json = JSON.parse(await f.text());
    } catch {
      return toast("הקובץ אינו JSON תקין", "err");
    }
    const r: any = await run(api.post("/api/workflows", { name: f.name.replace(/\.json$/, ""), workflow: json }), "workflow יובא");
    if (r) {
      await load();
      setSel(r.id);
    }
  };
  const w = wfs.find((x) => x.id === sel);
  const fields = ["prompt", "negative", "seed", "width", "height", "image", "frames"];
  const setMap = async (k: string, v: string) => {
    const m = { ...(w.mapping || {}) };
    if (!v) delete m[k];
    else {
      const [node, field] = v.split("::");
      m[k] = { node, field };
    }
    await run(api.patch(`/api/workflows/${w.id}/mapping`, m), "מיפוי נשמר");
    load();
  };
  const opts = w?.describe?.nodes?.flatMap((n: any) => (n.fields || []).filter((f: any) => !f.linked).map((f: any) => ({ v: `${n.id}::${f.name}`, l: `${n.id} ${n.title} · ${f.name}` }))) || [];
  return (
    <div className="panel">
      <h3>ComfyUI workflows</h3>
      <p className="muted">ייבא קובץ JSON. רק ייצוא API (Workflow → Export (API)) ניתן להרצה; קובץ עורך (nodes+links) מזוהה ומוסבר. לא מותקנים custom nodes, ופרטי רשת/credentials נחסמים.</p>
      <input type="file" accept=".json,application/json" aria-label="ייבוא workflow" onChange={(e) => e.target.files?.[0] && importFile(e.target.files[0])} />
      <div className="row" style={{ marginTop: 6 }}>
        {wfs.map((x) => (
          <button key={x.id} className={sel === x.id ? "primary" : ""} onClick={() => { setSel(x.id); setVal(null); }}>
            {x.name} · {x.format === "api" ? "API" : x.format === "editor" ? "עורך" : "לא מוכר"}
          </button>
        ))}
      </div>
      {w && (
        <div className="col" style={{ marginTop: 8 }}>
          <div className="note">{w.describe.explain_he}</div>
          {w.describe.problems?.map((p: string) => <div key={p} className="blocker">{p}</div>)}
          {w.format === "api" && (
            <>
              <table>
                <thead><tr><th>שדה באולפן</th><th>שדה קיים ב־workflow</th></tr></thead>
                <tbody>
                  {fields.map((k) => (
                    <tr key={k}>
                      <td>{k}</td>
                      <td>
                        <select aria-label={`מיפוי ${k}`} value={w.mapping?.[k] ? `${w.mapping[k].node}::${w.mapping[k].field}` : ""} onChange={(e) => setMap(k, e.target.value)}>
                          <option value="">— לא ממופה —</option>
                          {opts.map((o: any) => <option key={o.v} value={o.v}>{o.l}</option>)}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="muted">{w.mapping_confirmed ? "המיפוי אושר על ידך." : "מיפוי מוצע אוטומטית — בדוק ושמור כדי לאשר."}</div>
              <div className="row">
                <button onClick={async () => setVal(await api.post(`/api/workflows/${w.id}/validate`))}>אמת צמתים ומודלים מול ComfyUI</button>
                <a href={`/api/workflows/${w.id}/original`}><button>הורד workflow מקורי</button></a>
              </div>
              {val && (
                <div className={val.ok ? "note" : "blocker"}>
                  {val.ok ? "✓ כל הצמתים והמודלים קיימים בשרת." : val.kind === "unavailable" ? `שרת לא זמין: ${val.error}` : (
                    <>
                      {val.missing_nodes?.length > 0 && <div>צמתים חסרים: {val.missing_nodes.map((n: any) => n.class_type).join(", ")}</div>}
                      {val.missing_models?.length > 0 && <div>מודלים חסרים: {val.missing_models.map((m: any) => m.value).join(", ")}</div>}
                      {val.error && <div>{val.error}</div>}
                    </>
                  )}
                </div>
              )}
            </>
          )}
          <details>
            <summary>צמתים ושדות ({w.describe.nodes.length})</summary>
            <table>
              <tbody>
                {w.describe.nodes.map((n: any) => (
                  <tr key={n.id}><td>{n.id}</td><td className="ltr">{n.class_type}</td><td className="ltr mono">{(n.fields || []).map((f: any) => f.name + (f.linked ? "↔" : "")).join(", ")}</td></tr>
                ))}
              </tbody>
            </table>
          </details>
        </div>
      )}
    </div>
  );
}

export default function Connections() {
  const [chk, setChk] = useState<any>(null);
  const [s, setS] = useState<any>(null);
  const [tests, setTests] = useState<any>({});
  const load = async () => {
    setChk(null);
    setChk(await api.get("/api/system/check"));
    setS(await api.get("/api/settings"));
  };
  useEffect(() => {
    load();
  }, []);
  const test = async (n: string) => setTests({ ...tests, [n]: await api.post(`/api/connections/test/${n}`) });
  const [probe, setProbe] = useState<any>(null);
  const [probing, setProbing] = useState("");
  const doProbe = async (base_url: string, model: string, use_for: string) => {
    setProbing(model);
    const r: any = await run(api.post("/api/llm/probe", { base_url, model, use_for }));
    setProbing("");
    if (r) {
      setProbe(r);
      setS(await api.get("/api/settings"));
      window.dispatchEvent(new Event("studio:settings"));
    }
  };
  const save = async (patch: any) => {
    const r = await run(api.patch("/api/settings", patch), "נשמר");
    if (r) {
      setS(r);
      window.dispatchEvent(new Event("studio:settings"));
    }
  };
  if (!chk || !s) return <div className="muted">בודק את המחשב (קריאה בלבד, בלי התקנות)…</div>;
  const sys = chk.system;
  const ff = chk.ffmpeg;
  const missing: string[] = [];
  if (!ff.ffmpeg.selected) missing.push("FFmpeg");
  if (chk.comfyui.status !== "connected") missing.push("ComfyUI");
  if (!chk.mlx.length) missing.push("סביבת MLX");
  if (!chk.llm.length) missing.push("מודל שיחה מקומי");
  return (
    <div className="col">
      <div className="row">
        <h2 className="grow">חיבורים</h2>
        <button onClick={load}>בדוק שוב</button>
      </div>
      <div className="note">{chk.policy_he}</div>
      {missing.length > 0 && (
        <Blocker title={`חסר: ${missing.join(", ")}`}>
          האולפן ממשיך לעבוד עם מה שקיים. לכל רכיב חסר מופיע למטה מה הוא מאפשר ואיך לחבר אותו. האולפן לא מתקין דבר בעצמו.
        </Blocker>
      )}
      <div className="grid2">
        <div className="panel">
          <h3>המחשב</h3>
          <div>{sys.note_he}</div>
          <table>
            <tbody>
              <tr><td>מערכת</td><td>{sys.os} {sys.macos_version || ""}</td></tr>
              <tr><td>שבב</td><td>{sys.chip} ({sys.machine})</td></tr>
              <tr><td>זיכרון</td><td>{sys.memory_gb ?? "—"} GB</td></tr>
              <tr><td>אחסון פנוי</td><td>{sys.disk_free_gb} GB מתוך {sys.disk_total_gb} GB</td></tr>
              <tr><td>תיקיית נתונים</td><td className="mono">{sys.data_dir}</td></tr>
              <tr><td>Python</td><td className="mono">{chk.python.map((p: any) => `${p.version} (${p.path})`).join(" · ") || "לא נמצא"}</td></tr>
              <tr><td>Node</td><td className="mono">{chk.node.map((p: any) => `${p.version} (${p.path})`).join(" · ") || "לא נמצא (לא נדרש להפעלה)"}</td></tr>
            </tbody>
          </table>
        </div>
        <div className="panel">
          <h3>FFmpeg / FFprobe</h3>
          {["ffmpeg", "ffprobe"].map((n) => (
            <div key={n} className="field">
              <label>{n}</label>
              {ff[n].options.length === 0 ? (
                <span className="muted">לא נמצא</span>
              ) : (
                <select dir="ltr" aria-label={n} value={s.tools[n] || ff[n].selected || ""} onChange={(e) => save({ tools: { [n]: e.target.value } })}>
                  {ff[n].options.map((o: any) => <option key={o.path} value={o.path}>{o.path} — {o.version.slice(0, 40)}</option>)}
                </select>
              )}
            </div>
          ))}
          {ff.ffmpeg.features && (
            <div className="chips">
              {Object.entries(ff.ffmpeg.features).map(([k, v]: any) => <span key={k} className={`chip ${v ? "b-pass" : "b-fail"}`}>{k} {v ? "✓" : "✗"}</span>)}
            </div>
          )}
          {!ff.ffmpeg.selected && (
            <Blocker title="FFmpeg חסר">
              בלעדיו אין ניתוח וידאו/אודיו, אנימטיק ורנדר סרט. התקנה (לבחירתך, לא אוטומטית): <code>brew install ffmpeg</code> (Homebrew, ~100MB). אחרי ההתקנה לחץ ״בדוק שוב״.
            </Blocker>
          )}
          <button onClick={() => test("ffmpeg")}>בדיקת חיבור</button> {tests.ffmpeg && <span>{tests.ffmpeg.ok ? "✓ " + tests.ffmpeg.version : tests.ffmpeg.error}</span>}
        </div>
        <div className="panel">
          <h3>ComfyUI <Badge s={chk.comfyui.status} kind={chk.comfyui.status} /></h3>
          <div className="field">
            <label>כתובת מקומית</label>
            <input dir="ltr" key={"c" + s.comfyui.url} defaultValue={s.comfyui.url} aria-label="כתובת ComfyUI" onBlur={(e) => e.target.value !== s.comfyui.url && save({ comfyui: { url: e.target.value } })} />
          </div>
          {chk.comfyui.status === "connected" ? (
            <div>גרסה {chk.comfyui.version || "?"} · {chk.comfyui.devices?.join(", ")}</div>
          ) : (
            <Blocker title="ComfyUI לא עונה">
              {chk.comfyui.hint_he}
              {chk.comfyui.installs_seen?.length > 0 && <div>נמצאה תיקייה: <code>{chk.comfyui.installs_seen.join(", ")}</code></div>}
              <div>בלי ComfyUI: אפשר תכנון, פרומפטים, אנימטיק, עריכה מחומר שהעלית ונכסי דמו — אבל לא יצירת וידאו במודל.</div>
            </Blocker>
          )}
          <button onClick={() => test("comfyui")}>בדיקת חיבור (לא מפעיל רנדר)</button>{" "}
          {tests.comfyui && <span>{tests.comfyui.ok ? `✓ מחובר · בתור ${tests.comfyui.queue_pending}` : tests.comfyui.error}</span>}
        </div>
        <div className="panel">
          <h3>MLX (״Turbo MLX״)</h3>
          {chk.mlx.length === 0 ? (
            <Blocker title="לא נמצאה סביבת MLX">
              נבדקו מיקומים מקובלים (pipx, uv tools, pyenv, conda, Homebrew Python). אם התקנת MFLUX במקום אחר, אפשר להתקין/לחבר אותו בעצמך ולבדוק שוב. האולפן לא מוריד משקולות בלי אישור.
            </Blocker>
          ) : (
            chk.mlx.map((e: any) => (
              <div key={e.python} className="panel" style={{ marginBottom: 6 }}>
                <div className="mono">{e.python}</div>
                <div>חבילות: {Object.entries(e.packages).map(([k, v]) => `${k} ${v}`).join(", ")}</div>
                <div>יכולות: {e.capabilities.join(", ") || "—"} {e.z_image_turbo && "· Z-Image-Turbo (תמונות בלבד)"}</div>
                {e.commands.map((c: string) => (
                  <label key={c} className="row">
                    <input type="radio" name="mlxcmd" checked={s.mlx.command === `${e.bin}/${c}`} onChange={() => save({ mlx: { command: `${e.bin}/${c}`, python: e.python } })} />
                    <code>{c}</code>
                  </label>
                ))}
              </div>
            ))
          )}
          <div className="field">
            <label>מודל (אופציונלי)</label>
            <input dir="ltr" key={"m" + s.mlx.model} defaultValue={s.mlx.model} aria-label="מודל MLX" onBlur={(e) => save({ mlx: { model: e.target.value } })} />
          </div>
          <button onClick={() => test("mlx")}>בדיקת חיבור (קורא --help בלבד)</button>{" "}
          {tests.mlx && <span>{tests.mlx.ok ? `✓ ${tests.mlx.note_he} · דגלים: ${tests.mlx.flags.join(" ")}` : tests.mlx.error}</span>}
          <p className="muted">מנוע תמונות: סטילס, רפרנסים וסטוריבורד. לא מוצג כמנוע וידאו.</p>
        </div>
        <div className="panel">
          <h3>LTX-2.3 (וידאו עם סאונד, MLX)</h3>
          <p className="muted">מנוע וידאו מקומי דרך ltx-2-mlx, עם אותן משקולות ש־Turbo MLX משתמש בהן. רץ בלי הורדות (HF_HUB_OFFLINE).</p>
          <table>
            <tbody>
              <tr><td>פקודה</td><td className="mono ltr">{s.ltx?.command || "—"}</td></tr>
              <tr><td>משקולות</td><td className="mono ltr">{s.ltx?.model || "—"}</td></tr>
              <tr><td>Gemma</td><td className="mono ltr">{s.ltx?.gemma || "—"}</td></tr>
            </tbody>
          </table>
          <div className="row">
            <button onClick={async () => {
              const r: any = await api.post("/api/connections/ltx/autodetect");
              setTests({ ...tests, ltx: r });
              setS(await api.get("/api/settings"));
            }}>חבר אוטומטית</button>
            <label>מצב{" "}
              <select aria-label="מצב LTX" value={s.ltx?.mode || "distilled"} onChange={(e) => save({ ltx: { mode: e.target.value } })}>
                <option value="distilled">מהיר (distilled)</option>
                <option value="two-stage">איכות (two-stage, איטי יותר)</option>
                <option value="one-stage">one-stage</option>
              </select>
            </label>
            <label><input type="checkbox" checked={!!s.ltx?.low_ram} onChange={(e) => save({ ltx: { low_ram: e.target.checked } })} /> חיסכון בזיכרון (איטי יותר)</label>
          </div>
          <button onClick={() => test("ltx")}>בדיקת חיבור (לא מרנדר)</button>{" "}
          {tests.ltx && <span>{tests.ltx.ok ? "✓ מחובר · " + tests.ltx.note_he : tests.ltx.error}</span>}
          <p className="muted">זיכרון: המודל תופס כ־32GB. אל תריץ במקביל ל־Turbo MLX או לרנדר כבד ב־ComfyUI.</p>
        </div>
        <div className="panel">
          <h3>MiniMax H3 (וידאו עם סאונד, MLX-Serve)</h3>
          <p className="muted">
            מנוע וידאו מקומי של MiniMax H3 דרך MLX-Serve. וידאו וסאונד נוצרים יחד, מתמונת פתיחה או מטקסט, עם LoRA
            שנועד ל־H3. השרת רץ רק במחשב הזה (127.0.0.1) והאולפן מפעיל אותו לבד כשצריך.
          </p>
          <table>
            <tbody>
              <tr><td>שרת</td><td className="mono ltr">{s.h3?.url || "—"}</td></tr>
              <tr><td>mlx-serve</td><td className="mono ltr">{s.h3?.command || "—"}</td></tr>
              <tr><td>מודל</td><td className="mono ltr">{s.h3?.model_dir || "—"}</td></tr>
            </tbody>
          </table>
          <div className="row">
            <button onClick={async () => {
              const r: any = await api.post("/api/connections/h3/autodetect");
              setTests({ ...tests, h3: r });
              setS(await api.get("/api/settings"));
            }}>חבר אוטומטית</button>
            <label><input type="checkbox" checked={s.h3?.turbo !== false} onChange={(e) => save({ h3: { turbo: e.target.checked, steps: e.target.checked ? 8 : 30 } })} /> Turbo (8 צעדים, מהיר פי 3–4)</label>
            <label><input type="checkbox" checked={s.h3?.autostart !== false} onChange={(e) => save({ h3: { autostart: e.target.checked } })} /> להפעיל את השרת אוטומטית</label>
            <label>גודל{" "}
              <select aria-label="גודל H3" value={String(s.h3?.max_pixels || 522240)} onChange={(e) => save({ h3: { max_pixels: Number(e.target.value) } })}>
                <option value="262144">קטן ומהיר (~512p)</option>
                <option value="522240">רגיל (960×544)</option>
                <option value="1032192">גבוה (1344×768, איטי מאוד)</option>
              </select>
            </label>
          </div>
          <button onClick={() => test("h3")}>בדיקת חיבור (לא מרנדר)</button>{" "}
          {tests.h3 && <span>{tests.h3.ok ? "✓ " + tests.h3.note_he + (tests.h3.turbo ? " · Turbo זמין" : "") : tests.h3.error}</span>}
          <p className="muted">זיכרון: כ־26GB בזמן רינדור. האולפן משחרר אותו לפני מודל כבד אחר. רישיון המודל: MiniMax H3.</p>
        </div>
        <div className="panel">
          <h3>מודל שיחה מקומי</h3>
          {chk.llm.length === 0 && <Blocker title="לא נמצא שרת מודל מקומי">נבדקו Ollama (11434) ו־LM Studio (1234). בלי מודל — האולפן עובד במצב ידני/תבניות ומסמן זאת.</Blocker>}
          {chk.llm.map((l: any) => (
            <div key={l.name}>
              <b>{l.name}</b> <span className="mono">{l.base_url}</span>
              <div className="row">
                {l.models.map((m: string) => {
                  const pr = s.llm.probes?.[m]?.ok;
                  return (
                    <span key={m} className="row" style={{ gap: 4 }}>
                      <button
                        className={s.llm.model === m ? "primary" : ""}
                        disabled={!!probing}
                        title="בודק את המודל (שיחה בעברית, 3 שוטים, תמונה) ומשתמש בו רק אם עבר"
                        onClick={() => doProbe(l.base_url, m, "main")}
                      >
                        {probing === m ? `בודק ${m}…` : m}
                        {pr ? ` ${pr.chat ? "💬" : ""}${pr.json ? "🎬" : ""}${pr.vision ? "👁" : ""}` : ""}
                      </button>
                      <button className="small" disabled={!!probing} onClick={() => doProbe(l.base_url, m, "chat")}>
                        לשיחה
                      </button>
                    </span>
                  );
                })}
              </div>
            </div>
          ))}
          <div className="row">
            <label><input type="checkbox" checked={!!s.llm.enabled} onChange={(e) => save({ llm: { enabled: e.target.checked } })} /> פעיל</label>
            <label><input type="checkbox" checked={!!s.llm.vision} onChange={(e) => save({ llm: { vision: e.target.checked } })} /> המודל תומך בתמונות (ניתוח חזותי)</label>
          </div>
          <div className="field"><label>כתובת</label><input dir="ltr" key={"u" + s.llm.base_url} defaultValue={s.llm.base_url} onBlur={(e) => e.target.value !== s.llm.base_url && save({ llm: { base_url: e.target.value } })} /></div>
          <div className="field"><label>מודל</label><input dir="ltr" key={"l" + s.llm.model} defaultValue={s.llm.model} onBlur={(e) => e.target.value !== s.llm.model && save({ llm: { model: e.target.value } })} /></div>
          <div className="field">
            <label>מודל לשיחה בעברית (רשות)</label>
            <select dir="ltr" value={s.llm.chat_model || ""} onChange={(e) => save({ llm: { chat_model: e.target.value } })}>
              <option value="">אותו מודל כמו למעלה</option>
              {chk.llm.flatMap((l: any) => l.models).map((m: string) => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
            <div className="muted">השיחה וההבנה של הבקשות ילכו למודל הזה. ניתוח תמונות ממשיך במודל הראייה שלמעלה.</div>
          </div>
          <div className="muted">לחיצה על שם מודל מריצה בדיקה קצרה: השרת עונה, המודל מותקן, תשובה בעברית, 3 שוטים במבנה מסודר, וזיהוי צבע בתמונה. המודל נבחר רק אם עבר את בדיקת השיחה, וראייה מופעלת רק אם עבר את בדיקת התמונה. 💬 שיחה · 🎬 שוטים · 👁 ראייה</div>
          {probing && <div className="muted">בודק את {probing}… בפעם הראשונה המודל נטען לזיכרון וזה יכול לקחת דקה.</div>}
          <ProbeResult r={probe} />
          <button onClick={() => test("llm")}>בדיקת חיבור</button> {tests.llm && <span>{tests.llm.available ? "✓ זמין" : tests.llm.reason_he}</span>}
          <p className="muted">מנוי Claude Code אינו נותן API לאפליקציה. המודל כאן הוא מה שרץ אצלך מקומית.</p>
        </div>
        <CloudPanel />
      </div>
      <WorkflowPanel />
    </div>
  );
}
