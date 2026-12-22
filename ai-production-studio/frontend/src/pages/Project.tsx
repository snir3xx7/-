import React, { useEffect, useState } from "react";
import { api } from "../api";
import Chat from "../Chat";
import { usePoll, run } from "../ui";
import { currentPid, setCurrentPid } from "./Home";
import { BriefTab, ScriptTab, CharactersTab, ScenesTab, VersionsTab } from "../tabs/Docs";
import BoardTab from "../tabs/Board";
import BlockoutTab from "../tabs/Blockout";
import PromptsTab from "../tabs/Prompts";
import { RefsTab, MediaTab } from "../tabs/Media";
import MusicTab from "../tabs/Music";
import MomentsTab from "../tabs/Moments";
import TalkingTab from "../tabs/Talking";
import LookTab from "../tabs/Look";
import EditTab from "../tabs/Edit";
import { ProductionTab, QueueTab, ExportTab } from "../tabs/Production";

const TABS: [string, string][] = [
  ["brief", "בריף"],
  ["script", "תסריט"],
  ["characters", "דמויות"],
  ["scenes", "סצנות"],
  ["look", "לוק ויזואלי"],
  ["board", "לוח שוטים"],
  ["blockout", "סקיצה אפורה"],
  ["prompts", "פרומפטים"],
  ["refs", "רפרנסים"],
  ["media", "מדיה"],
  ["moments", "רגעים"],
  ["talking", "שורט מדבר"],
  ["music", "מוזיקה"],
  ["edit", "עריכה"],
  ["production", "הפקה"],
  ["queue", "תור עבודה"],
  ["export", "ייצוא"],
  ["versions", "גרסאות"],
];

// 18 tabs in 5 groups, in the order the work flows; the group of the open tab is shown with its tabs
const GROUPS: [string, string, string[]][] = [
  ["plan", "📝 תכנון", ["brief", "script", "characters", "scenes"]],
  ["look", "🎨 מראה ושוטים", ["look", "board", "blockout", "prompts", "refs"]],
  ["media", "🎞 חומרים וסאונד", ["media", "music", "moments", "talking"]],
  ["make", "🎬 הפקה ועריכה", ["production", "edit", "queue"]],
  ["out", "📦 מסירה", ["export", "versions"]],
];
const TAB_LABEL: Record<string, string> = Object.fromEntries(TABS);

export type TabProps = { pid: string; doc: any; reload: () => void };

// Per project: may planning text go to the cloud brain chosen in Settings? Shown only once the cloud route is on.
function CloudSwitch({ pid, doc, reload }: { pid: string; doc: any; reload: () => void }) {
  const [on, setOn] = useState(false);
  useEffect(() => {
    api.get("/api/cloud/status").then((s: any) => setOn(!!s.enabled && (s.agents || []).length > 0)).catch(() => {});
  }, [pid]);
  if (!on) return null;
  const allow = !!doc.allow_cloud;
  const flip = async () => {
    if (!allow && !confirm("לאשר שטקסט התכנון של הפרויקט הזה (בקשה, בריף, שוטים, תסריט) יישלח לחברת הענן שנבחרה לסוכנים? תמונות, וידאו וקבצים לא יוצאים.")) return;
    if (await run(api.post(`/api/projects/${pid}/cloud`, { allow: !allow }), allow ? "הפרויקט חזר למקומי בלבד" : "מותר לשלוח לענן בפרויקט הזה")) reload();
  };
  return (
    <label className="row small" style={{ gap: 4 }} title="ברירת המחדל לכל פרויקט: מקומי בלבד">
      <input type="checkbox" checked={allow} onChange={flip} aria-label="מותר לשלוח לענן" />
      {allow ? "☁️ מותר לשלוח לענן" : "🔒 מקומי בלבד"}
    </label>
  );
}

export default function ProjectPage({ pid: pidParam, tab }: { pid?: string; tab: string }) {
  const pid = pidParam || currentPid();
  const [showChat, setShowChatRaw] = useState(localStorage.getItem("chat") !== "0");
  const setShowChat = (v: boolean) => { localStorage.setItem("chat", v ? "1" : "0"); setShowChatRaw(v); };
  const advanced = !!localStorage.getItem("advanced");
  const [session, setSession] = useState<any>(null);
  useEffect(() => {
    if (pid) setCurrentPid(pid);
    api.get("/api/session").then(setSession);
  }, [pid]);
  const [doc, reload] = usePoll(() => api.get(`/api/projects/${pid}`), 2500, [pid]);
  if (!pid) return <div className="empty">בחר או צור פרויקט במסך הבית.</div>;
  if (!doc) return <div className="muted">טוען פרויקט…</div>;
  const props: TabProps = { pid, doc, reload };
  return (
    <div>
      <div className="row" style={{ marginBottom: 8 }}>
        <h2 style={{ margin: 0 }}>{doc.name}</h2>
        <span className="muted">
          {advanced ? `גרסה ${doc._version} · ` : ""}{doc.planned_duration ?? 0} ש׳ · {doc.shots.length} שוטים · {doc.brief.aspect}
        </span>
        {doc.production?.active && (
          <span className="badge b-running">
            בהפקה: {(doc.production.steps || []).find((s: any) => s.key === doc.production.stage)?.label || doc.production.stage}
          </span>
        )}
        <span className="spacer" />
        <CloudSwitch pid={pid} doc={doc} reload={reload} />
        <button className="small" onClick={() => setShowChat(!showChat)}>
          {showChat ? "הסתר צ׳אט" : "הצג צ׳אט מפיק"}
        </button>
      </div>
      <nav className="tabs tab-groups" aria-label="קבוצות לשוניות">
        {GROUPS.map(([g, l, ks]) => (
          <button key={g} className={ks.includes(tab) ? "on" : ""} onClick={() => !ks.includes(tab) && (location.hash = `#/p/${pid}/${ks[0]}`)}>
            {l}
          </button>
        ))}
      </nav>
      <nav className="tabs sub-tabs" aria-label="לשוניות פרויקט">
        {(GROUPS.find(([, , ks]) => ks.includes(tab))?.[2] || GROUPS[0][2]).map((k) => (
          <button key={k} className={tab === k ? "on" : ""} onClick={() => (location.hash = `#/p/${pid}/${k}`)}>
            {TAB_LABEL[k]}
          </button>
        ))}
      </nav>
      <div className={`proj-layout ${showChat ? "" : "nochat"}`}>
        <div style={{ minWidth: 0 }}>
          {tab === "brief" && <BriefTab {...props} />}
          {tab === "script" && <ScriptTab {...props} />}
          {tab === "characters" && <CharactersTab {...props} />}
          {tab === "scenes" && <ScenesTab {...props} />}
          {tab === "look" && <LookTab {...props} />}
          {tab === "board" && <BoardTab {...props} />}
          {tab === "blockout" && <BlockoutTab {...props} />}
          {tab === "prompts" && <PromptsTab {...props} />}
          {tab === "refs" && <RefsTab {...props} />}
          {tab === "media" && <MediaTab {...props} />}
          {tab === "music" && <MusicTab {...props} />}
          {tab === "moments" && <MomentsTab {...props} />}
          {tab === "talking" && <TalkingTab {...props} />}
          {tab === "edit" && <EditTab {...props} />}
          {tab === "production" && <ProductionTab {...props} />}
          {tab === "queue" && <QueueTab {...props} />}
          {tab === "export" && <ExportTab {...props} />}
          {tab === "versions" && <VersionsTab {...props} />}
        </div>
        {showChat && (
          <div style={{ height: "calc(100vh - 170px)", position: "sticky", top: 0 }}>
            <Chat pid={pid} llm={session?.llm} onChanged={reload} />
          </div>
        )}
      </div>
    </div>
  );
}
