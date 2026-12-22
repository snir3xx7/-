import React, { useState } from "react";
import { api } from "./api";
import { usePoll } from "./ui";
import { dur, ProgressHead } from "./AgentTimeline";

// The virtual studio: the same activity as the agents' time line (/activity), drawn as one isometric room.
// Every agent has a station (director's chair, camera and the Mac that renders, editing desk, sound console, …).
// Whoever works right now moves, their screens light up and a bubble says what they are doing. Read-only and
// drawn by hand in SVG (no 3D library): it costs nothing to show and nothing here changes a project.

const S = 22; // pixels per metre of the room
const C30 = 0.866;
const W = 17; // room width (x, along the back-right wall)
const D = 14; // room depth (y, along the back-left wall)
const H = 5; // wall height
type P = [number, number];
const iso = (x: number, y: number, z = 0): P => [(x - y) * C30 * S, (x + y) * 0.5 * S - z * S];
const pts = (...ps: P[]) => ps.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");

function tint(hex: string, k: number) {
  const n = parseInt(hex.slice(1), 16);
  const c = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => Math.round(Math.min(255, v * k)));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

type BoxOpt = { top?: string; fy?: string; fx?: string; fyCls?: string; fxCls?: string };
function box(x: number, y: number, z: number, w: number, d: number, h: number, c: string, o: BoxOpt = {}) {
  return (
    <g>
      <polygon points={pts(iso(x, y + d, z), iso(x + w, y + d, z), iso(x + w, y + d, z + h), iso(x, y + d, z + h))}
               fill={o.fy || tint(c, 0.8)} className={o.fyCls} />
      <polygon points={pts(iso(x + w, y, z), iso(x + w, y + d, z), iso(x + w, y + d, z + h), iso(x + w, y, z + h))}
               fill={o.fx || tint(c, 0.62)} className={o.fxCls} />
      <polygon points={pts(iso(x, y, z + h), iso(x + w, y, z + h), iso(x + w, y + d, z + h), iso(x, y + d, z + h))}
               fill={o.top || tint(c, 1.12)} />
    </g>
  );
}
// flat shapes on a plane: facing the viewer (y = const), on the left wall (x = const), on a top (z = const)
const quadY = (y: number, x1: number, x2: number, z1: number, z2: number, fill: string, cls?: string) => (
  <polygon className={cls} points={pts(iso(x1, y, z1), iso(x2, y, z1), iso(x2, y, z2), iso(x1, y, z2))} fill={fill} />
);
const quadX = (x: number, y1: number, y2: number, z1: number, z2: number, fill: string, cls?: string) => (
  <polygon className={cls} points={pts(iso(x, y1, z1), iso(x, y2, z1), iso(x, y2, z2), iso(x, y1, z2))} fill={fill} />
);
const quadZ = (z: number, x1: number, y1: number, x2: number, y2: number, fill: string) => (
  <polygon points={pts(iso(x1, y1, z), iso(x2, y1, z), iso(x2, y2, z), iso(x1, y2, z))} fill={fill} />
);
const line = (a: P, b: P, stroke: string, w = 1.6) => <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke={stroke} strokeWidth={w} strokeLinecap="round" />;
// text written on the back-right wall (y = 0), along it
const wallText = (x: number, z: number) => {
  const p = iso(x, 0.03, z);
  return `matrix(${C30},0.5,0,1,${p[0].toFixed(1)},${p[1].toFixed(1)})`;
};

const SCREEN_OFF = "#18202e";
const scr = (on: boolean) => (on ? "url(#rm-screen)" : SCREEN_OFF);

// furniture: depth decides the drawing order (far first); `lanes` light it up while one of them works
type Piece = { id: string; depth: number; lanes: string[]; draw: (on: boolean) => JSX.Element };
const PIECES: Piece[] = [
  { id: "moodboard", depth: 3, lanes: ["visual"], draw: (on) => (
    <>
      {quadX(0.02, 1, 4.6, 1.3, 3.5, "#141925")}
      {[0, 1, 2].flatMap((i) => [0, 1].map((j) => (
        <React.Fragment key={`${i}${j}`}>
          {quadX(0.04, 1.2 + i * 1.15, 2.2 + i * 1.15, 1.5 + j * 1.0, 2.35 + j * 1.0,
            ["#e8833a", "#4a90d9", "#9b59b6", "#25d0a5", "#f0c419", "#d9534f"][i * 2 + j], on ? "glow-soft" : "")}
        </React.Fragment>
      )))}
      {box(0.3, 2.1, 0, 1.3, 2.2, 0.78, "#6b4a33")}
      {box(0.6, 2.9, 0.78, 0.7, 0.9, 0.05, "#222", { top: scr(on) })}
    </>
  ) },
  { id: "greenscreen", depth: 8, lanes: [], draw: () => (
    <>
      {quadX(0.02, 5.6, 9.6, 0, 4.4, "#1f8a4c")}
      {quadZ(0.01, 0, 5.6, 1.6, 9.6, "#1d7a44")}
      {line(iso(1.6, 5.2, 0), iso(1.6, 5.2, 2.6), "#555")}
      {box(1.25, 4.9, 2.5, 0.7, 0.5, 0.6, "#ddd", { fy: "#fff8e0", fx: "#e8e0c8" })}
    </>
  ) },
  { id: "director", depth: 6.5, lanes: ["director"], draw: (on) => (
    <>
      {line(iso(4.3, 2.4, 0), iso(4.3, 2.4, 0.9), "#7a5a3a", 2)}
      {line(iso(5.1, 2.4, 0), iso(5.1, 2.4, 0.9), "#7a5a3a", 2)}
      {line(iso(4.3, 3.2, 0), iso(4.3, 3.2, 0.9), "#7a5a3a", 2)}
      {line(iso(5.1, 3.2, 0), iso(5.1, 3.2, 0.9), "#7a5a3a", 2)}
      {box(4.2, 2.3, 0.9, 1.0, 1.0, 0.08, "#a8322d")}
      {box(4.2, 2.3, 0.98, 1.0, 0.08, 0.8, "#a8322d")}
      {line(iso(6.4, 1.7, 0), iso(6.4, 1.7, 1.4), "#333", 2.2)}
      {box(5.8, 1.6, 1.4, 1.3, 0.1, 0.85, "#111", { fy: scr(on), fyCls: on ? "glow" : "" })}
      {box(6.9, 3.0, 0, 0.6, 0.15, 0.45, "#222", { top: "#fff" })}
    </>
  ) },
  { id: "camera", depth: 12, lanes: ["video_operator"], draw: (on) => (
    <>
      {line(iso(9.4, 2.4, 1.5), iso(8.8, 1.8, 0), "#2a2a2a", 2)}
      {line(iso(9.4, 2.4, 1.5), iso(10.0, 1.9, 0), "#2a2a2a", 2)}
      {line(iso(9.4, 2.4, 1.5), iso(9.4, 3.1, 0), "#2a2a2a", 2)}
      {box(9.0, 2.0, 1.5, 0.9, 0.65, 0.55, "#30343f")}
      {box(9.15, 2.65, 1.6, 0.4, 0.45, 0.35, "#0d0d0d")}
      <circle cx={iso(9.85, 2.1, 2.2)[0]} cy={iso(9.85, 2.1, 2.2)[1]} r={2.6} fill={on ? "#ff3b3b" : "#552222"} className={on ? "led" : ""} />
    </>
  ) },
  { id: "mac", depth: 16.5, lanes: ["video_operator"], draw: (on) => (
    <>
      {box(15.2, 0.4, 0, 1.4, 1.1, 3.0, "#1d212b")}
      {[0, 1, 2, 3, 4, 5].map((j) => (
        <React.Fragment key={j}>
          {quadY(1.51, 15.35, 16.45, 2.75 - j * 0.42, 2.45 - j * 0.42, "#2a303d")}
          <circle cx={iso(15.5, 1.51, 2.6 - j * 0.42)[0]} cy={iso(15.5, 1.51, 2.6 - j * 0.42)[1]} r={1.6}
                  fill={on ? (j % 2 ? "#25d0a5" : "#7aa2ff") : "#2f3a3a"} className={on ? `led d${j % 3}` : ""} />
        </React.Fragment>
      ))}
    </>
  ) },
  { id: "editor", depth: 10.5, lanes: ["film_editor"], draw: (on) => (
    <>
      {box(3.4, 6.4, 0, 2.9, 1.2, 0.78, "#3a2a20")}
      {[3.6, 4.9].map((x, i) => (
        <React.Fragment key={x}>
          {line(iso(x + 0.55, 6.6, 0.78), iso(x + 0.55, 6.6, 1.0), "#222", 2)}
          {box(x, 6.5, 1.0, 1.15, 0.1, 0.72, "#111", { fy: scr(on), fyCls: on ? "glow" : "" })}
          {on && i === 1 && [0, 1, 2].map((k) => (
            <React.Fragment key={k}>{quadY(6.61, x + 0.1 + k * 0.33, x + 0.38 + k * 0.33, 1.18 + (k % 2) * 0.16, 1.3 + (k % 2) * 0.16,
              ["#f0c419", "#25d0a5", "#e8833a"][k])}</React.Fragment>
          ))}
        </React.Fragment>
      ))}
      {quadZ(0.79, 4.2, 7.0, 5.4, 7.3, "#20242c")}
    </>
  ) },
  { id: "producer", depth: 15.5, lanes: ["producer", "reviewer"], draw: (on) => (
    <>
      {quadZ(0.01, 7.6, 5.6, 11.6, 9.6, "#3b2f4a")}
      {box(8.4, 6.6, 0, 2.3, 1.6, 0.75, "#2c3550")}
      {box(8.8, 6.9, 0.75, 0.9, 0.6, 0.04, "#555", {})}
      {box(8.8, 6.9, 0.79, 0.9, 0.06, 0.55, "#333", { fy: scr(on), fyCls: on ? "glow" : "" })}
      {quadZ(0.76, 9.9, 7.2, 10.4, 7.9, "#f2f2f2")}
    </>
  ) },
  { id: "sound", depth: 20.5, lanes: ["sound_editor"], draw: (on) => (
    <>
      {box(12.3, 5.3, 0, 0.7, 0.7, 1.9, "#1b1b1f")}
      <ellipse cx={iso(12.65, 6.01, 1.3)[0]} cy={iso(12.65, 6.01, 1.3)[1]} rx={6} ry={7} fill="#333" />
      {box(15.6, 5.3, 0, 0.7, 0.7, 1.9, "#1b1b1f")}
      <ellipse cx={iso(15.95, 6.01, 1.3)[0]} cy={iso(15.95, 6.01, 1.3)[1]} rx={6} ry={7} fill="#333" />
      {box(13.0, 6.5, 0, 2.5, 1.2, 0.85, "#262a33")}
      {[0, 1, 2, 3, 4, 5, 6].map((k) => (
        <React.Fragment key={k}>{quadZ(0.86, 13.2 + k * 0.32, 6.7, 13.3 + k * 0.32, 7.5, on && k % 2 ? "#f5b84b" : "#4a5060")}</React.Fragment>
      ))}
      {line(iso(14.9, 8.9, 0), iso(14.9, 8.9, 1.7), "#444", 1.8)}
      <circle cx={iso(14.9, 8.9, 1.8)[0]} cy={iso(14.9, 8.9, 1.8)[1]} r={3.2} fill={on ? "#bbb" : "#777"} />
    </>
  ) },
  { id: "writers", depth: 12.5, lanes: ["preprod", "writer", "prompt_engineer"], draw: (on) => (
    <>
      {box(0.8, 9.9, 0, 2.7, 1.6, 0.75, "#6b4a33")}
      {quadZ(0.76, 1.0, 10.1, 1.6, 10.7, "#f2f2f2")}
      {quadZ(0.76, 2.0, 10.5, 2.6, 11.1, "#f2f2f2")}
      {box(2.7, 10.1, 0.75, 0.6, 0.4, 0.03, "#444", { top: scr(on) })}
      {line(iso(1.2, 11.1, 0.75), iso(1.2, 11.1, 1.4), "#999", 1.4)}
      <circle cx={iso(1.2, 11.1, 1.45)[0]} cy={iso(1.2, 11.1, 1.45)[1]} r={3} fill={on ? "#ffd27a" : "#777"} />
    </>
  ) },
  { id: "analyst", depth: 17.5, lanes: ["video_analyst"], draw: (on) => (
    <>
      {box(6.2, 10.6, 0, 1.9, 1.0, 0.78, "#2f3546")}
      {box(6.4, 10.7, 0.9, 1.3, 0.1, 0.75, "#111", { fy: scr(on), fyCls: on ? "glow" : "" })}
      {on && [0.25, 0.5, 0.35, 0.6].map((hh, k) => (
        <React.Fragment key={k}>{quadY(10.81, 6.55 + k * 0.28, 6.72 + k * 0.28, 1.0, 1.0 + hh, "#7aa2ff")}</React.Fragment>
      ))}
    </>
  ) },
  { id: "qc", depth: 21.5, lanes: ["qc"], draw: (on) => (
    <>
      {box(9.8, 10.6, 0, 1.9, 1.0, 0.78, "#2f3546")}
      {box(10.0, 10.7, 0.9, 1.3, 0.1, 0.75, "#111", { fy: scr(on), fyCls: on ? "glow" : "" })}
      <circle cx={iso(11.5, 11.3, 0.95)[0]} cy={iso(11.5, 11.3, 0.95)[1]} r={4.5} fill="none" stroke="#c9d1e6" strokeWidth={1.8} />
    </>
  ) },
  { id: "delivery", depth: 25, lanes: ["delivery"], draw: (on) => (
    <>
      {box(13.4, 10.3, 0, 2.1, 1.2, 0.78, "#2c3550")}
      <ellipse cx={iso(14.0, 10.9, 0.8)[0]} cy={iso(14.0, 10.9, 0.8)[1] - 5} rx={9} ry={9} fill="#1c1c1c" stroke="#888" strokeWidth={1.5} className={on ? "spin" : ""} />
      {box(14.8, 10.6, 0.78, 0.5, 0.35, 0.2, "#c9d1e6")}
    </>
  ) },
];

// who stands where (in front of their station), and their shirt colour
const PEOPLE: { lane: string; x: number; y: number; shirt: string; hair: string }[] = [
  { lane: "visual", x: 2.3, y: 3.6, shirt: "#c58cff", hair: "#2a1a12" },
  { lane: "director", x: 5.4, y: 4.0, shirt: "#e8833a", hair: "#111" },
  { lane: "video_operator", x: 10.6, y: 3.6, shirt: "#4a90d9", hair: "#5a3a1a" },
  { lane: "web_generator", x: 13.4, y: 3.6, shirt: "#2bb3a3", hair: "#2a1a12" },
  { lane: "film_editor", x: 4.9, y: 8.4, shirt: "#25d0a5", hair: "#111" },
  { lane: "producer", x: 9.0, y: 8.9, shirt: "#7aa2ff", hair: "#3a2412" },
  { lane: "reviewer", x: 11.6, y: 7.0, shirt: "#9aa0a6", hair: "#888" },
  { lane: "sound_editor", x: 14.0, y: 8.5, shirt: "#f5b84b", hair: "#111" },
  { lane: "preprod", x: 1.4, y: 9.3, shirt: "#d9534f", hair: "#6a4a2a" },
  { lane: "writer", x: 0.6, y: 12.4, shirt: "#5cb85c", hair: "#111" },
  { lane: "prompt_engineer", x: 3.9, y: 11.9, shirt: "#9b59b6", hair: "#2a1a12" },
  { lane: "video_analyst", x: 7.3, y: 12.3, shirt: "#4ac0d9", hair: "#111" },
  { lane: "qc", x: 10.9, y: 12.3, shirt: "#e0e0e0", hair: "#3a2412" },
  { lane: "delivery", x: 14.5, y: 12.2, shirt: "#ff7a7a", hair: "#111" },
];
const NAMES: Record<string, string> = {
  producer: "מפיק ראשי", reviewer: "בודק דרישות", preprod: "קדם־הפקה", director: "במאי", visual: "מעצב חזותי",
  writer: "תסריטאי", prompt_engineer: "כותב פרומפטים", sound_editor: "עורך סאונד", video_analyst: "אנליסט וידאו",
  video_operator: "מפעיל וידאו", web_generator: "סוכן אתרים", qc: "בקר איכות", film_editor: "עורך קולנועי", delivery: "אחראי מסירה",
};
const ST: Record<string, string> = { waiting: "ממתין", done: "הסתיים", running: "עובד עכשיו", failed: "נכשל", cancelled: "בוטל", queued: "בתור" };
const cut = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

function Person({ x, y, shirt, hair, state }: { x: number; y: number; shirt: string; hair: string; state: string }) {
  const [px, py] = iso(x, y, 0);
  return (
    <g className={`rp ${state}`} transform={`translate(${px.toFixed(1)},${py.toFixed(1)})`}>
      <ellipse cx={0} cy={0} rx={9} ry={4} fill="rgba(0,0,0,.35)" />
      <g className="rp-body">
        <rect x={-5} y={-16} width={4} height={16} rx={2} fill="#2b2f3a" />
        <rect x={1} y={-16} width={4} height={16} rx={2} fill="#2b2f3a" />
        <rect x={-7.5} y={-33} width={15} height={19} rx={5} fill={shirt} />
        <circle cx={0} cy={-39} r={6} fill="#e9c4a0" />
        <path d="M-6.2,-39.5 a6.2,6.2 0 0 1 12.4,0 z" fill={hair} />
      </g>
    </g>
  );
}

export default function StudioRoom({ pid, compact, noHead }: { pid: string; compact?: boolean; noHead?: boolean }) {
  const [d] = usePoll(() => api.get(`/api/projects/${pid}/activity`), 3000, [pid]);
  const [sel, setSel] = useState<string | null>(null);
  if (!d) return <div className="muted">טוען את האולפן…</div>;
  const items: any[] = d.items || [];
  const laneInfo: Record<string, any> = {};
  for (const ln of d.lanes || []) laneInfo[ln.id] = ln;
  const name = (id: string) => laneInfo[id]?.name || NAMES[id] || id;
  const now = (id: string) => items.filter((i) => i.lane === id && i.status === "running").sort((a, b) => b.start - a.start)[0];
  const last = (id: string) => items.filter((i) => i.lane === id).sort((a, b) => (b.end || b.start) - (a.end || a.start))[0];
  const busy = (id: string) => !!now(id) || !!laneInfo[id]?.busy;
  const state = (id: string) => {
    if (busy(id)) return "busy";
    const l = last(id);
    if (l?.status === "failed") return "failed";
    if (laneInfo[id]?.queued) return "queued";
    return l ? "done" : "idle";
  };
  const p = d.progress || {};
  const running = p.state === "running";
  const pct = p.state === "done" ? 100 : p.percent ?? 0;
  const screenLine = p.state === "done" ? "הסרט מוכן" : p.state === "waiting" ? "ממתין לאישור שלך" : running ? (p.stage_label || "בהפקה") : "האולפן פנוי";
  // furniture and people together, far first
  const scene: { depth: number; el: JSX.Element }[] = [
    ...PIECES.map((pc) => ({ depth: pc.depth, el: <g key={pc.id} className="rm-piece">{pc.draw(pc.lanes.some(busy))}</g> })),
    ...PEOPLE.map((pp) => ({
      depth: pp.x + pp.y,
      el: (
        <g key={pp.lane} className={`rm-who ${sel === pp.lane ? "on" : ""}`} role="button" tabIndex={0}
           aria-label={`${name(pp.lane)}: ${ST[state(pp.lane) === "busy" ? "running" : state(pp.lane)] || "פנוי"}`}
           onClick={() => setSel(sel === pp.lane ? null : pp.lane)}
           onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") setSel(sel === pp.lane ? null : pp.lane); }}>
          <Person {...pp} state={state(pp.lane)} />
        </g>
      ),
    })),
  ].sort((a, b) => a.depth - b.depth);
  const selItems = sel ? items.filter((i) => i.lane === sel).sort((a, b) => b.start - a.start).slice(0, 8) : [];
  const vb = { x: -D * C30 * S - 20, y: -H * S - 34, w: (W + D) * C30 * S + 40, h: (W + D) * 0.5 * S + H * S + 70 };
  return (
    <div className={`room ${compact ? "compact" : ""}`}>
      {!noHead && <ProgressHead p={d.progress} compact={compact} />}
      <svg viewBox={`${vb.x} ${vb.y} ${vb.w} ${vb.h}`} className="room-svg" role="img"
           aria-label={`האולפן הווירטואלי: ${(d.lanes || []).filter((l: any) => l.busy).map((l: any) => l.name).join(", ") || "אף סוכן לא עובד כרגע"}`}>
        <defs>
          <linearGradient id="rm-screen" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#7aa2ff" /><stop offset="1" stopColor="#9b7aff" />
          </linearGradient>
          <linearGradient id="rm-wall-screen" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#0f1a33" /><stop offset="1" stopColor="#1d1240" />
          </linearGradient>
          <pattern id="rm-brick" width="22" height="11" patternUnits="userSpaceOnUse" patternTransform={`matrix(${C30} 0.5 0 1 0 0)`}>
            <rect width="22" height="11" fill="#6a3a2c" />
            <path d="M0 10.5H22M11 0V5.5M0 5.5H22M0 5.5V11M22 5.5V11" stroke="#4a281e" strokeWidth="1" />
          </pattern>
          <pattern id="rm-wood" width="16" height="40" patternUnits="userSpaceOnUse" patternTransform={`matrix(${C30} -0.5 0 1 0 0)`}>
            <rect width="16" height="40" fill="#4a3226" /><path d="M15.5 0V40" stroke="#36241b" strokeWidth="1" />
          </pattern>
          <radialGradient id="rm-lamp"><stop offset="0" stopColor="#ffd9a0" stopOpacity=".9" /><stop offset="1" stopColor="#ffd9a0" stopOpacity="0" /></radialGradient>
        </defs>
        {/* floor and walls */}
        {box(0, 0, -0.25, W, D, 0.25, "#5b4636", { top: "#5e4838" })}
        {Array.from({ length: W - 1 }, (_, i) => <React.Fragment key={i}>{line(iso(i + 1, 0), iso(i + 1, D), "rgba(0,0,0,.18)", 1)}</React.Fragment>)}
        {box(-0.35, 0, -0.25, 0.35, D, H + 0.25, "#3d2b22", { fx: "url(#rm-wood)" })}
        {box(0, -0.35, -0.25, W, 0.35, H + 0.25, "#6a3a2c", { fy: "url(#rm-brick)" })}
        {box(-0.35, -0.35, -0.25, 0.35, 0.35, H + 0.25, "#2a1d17")}
        {/* the big screen on the wall: how far the production is */}
        {quadY(0.02, 2.4, 8.4, 2.0, 4.5, "#0b0d12")}
        {quadY(0.03, 2.6, 8.2, 2.15, 4.35, "url(#rm-wall-screen)", running ? "glow-soft" : "")}
        {quadY(0.04, 2.9, 2.9 + 5.0 * (pct / 100), 2.35, 2.5, "#25d0a5")}
        <text transform={wallText(5.4, 3.5)} className="rm-wall-t big">{p.state && p.state !== "none" ? `${pct}%` : "🎬"}</text>
        <text transform={wallText(5.4, 2.85)} className="rm-wall-t">{cut(screenLine, 19)}</text>
        {/* on-air sign */}
        {quadY(0.02, 10.2, 12.6, 3.5, 4.2, running ? "#c81e1e" : "#3a1c1c", running ? "onair" : "")}
        <text transform={wallText(11.4, 3.68)} className="rm-wall-t sign">{running ? "בהפקה" : "פנוי"}</text>
        {/* wall lamps */}
        {[[0.02, 5.0], [0.02, 10.5]].map(([, y], i) => (
          <React.Fragment key={"l" + i}>
            <circle cx={iso(0, y, 4.2)[0]} cy={iso(0, y, 4.2)[1]} r={26} fill="url(#rm-lamp)" />
            <circle cx={iso(0, y, 4.2)[0]} cy={iso(0, y, 4.2)[1]} r={3.2} fill="#ffe2b0" />
          </React.Fragment>
        ))}
        {[9.4, 14.2].map((x, i) => (
          <React.Fragment key={"r" + i}>
            <circle cx={iso(x, 0, 4.3)[0]} cy={iso(x, 0, 4.3)[1]} r={26} fill="url(#rm-lamp)" />
            <circle cx={iso(x, 0, 4.3)[0]} cy={iso(x, 0, 4.3)[1]} r={3.2} fill="#ffe2b0" />
          </React.Fragment>
        ))}
        {scene.map((s) => s.el)}
        {/* top layer: name tags, what each one is doing, waiting work */}
        {PEOPLE.map((pp) => {
          const [px, py] = iso(pp.x, pp.y, 0);
          const st = state(pp.lane);
          const n = name(pp.lane);
          const cur = now(pp.lane);
          const q = laneInfo[pp.lane]?.queued || 0;
          const tw = n.length * 6.2 + 14;
          const bub = cur ? cut(cur.title, 28) : "";
          const bw = bub.length * 5.9 + 16;
          return (
            <g key={"t" + pp.lane} className={`rm-tag s-${st}`} onClick={() => setSel(sel === pp.lane ? null : pp.lane)}>
              <rect x={px - tw / 2} y={py + 6} width={tw} height={14} rx={7} />
              <text x={px} y={py + 16.5} textAnchor="middle">{st === "failed" ? "⚠ " : st === "done" ? "✓ " : ""}{n}</text>
              {q > 0 && (
                <g className="rm-q"><circle cx={px + tw / 2} cy={py + 7} r={7} /><text x={px + tw / 2} y={py + 10.5} textAnchor="middle">+{q}</text></g>
              )}
              {bub && (
                <g className="rm-bubble">
                  <rect x={px - bw / 2} y={py - 72} width={bw} height={17} rx={8} />
                  <path d={`M${px - 4},${py - 55.5} L${px},${py - 49} L${px + 4},${py - 55.5} z`} />
                  <text x={px} y={py - 60} textAnchor="middle">{bub}</text>
                </g>
              )}
            </g>
          );
        })}
      </svg>
      <div className="room-legend muted">
        לחיצה על דמות מראה מה היא עשתה · מי שזז ומסכו דולק עובד עכשיו · <span className="rm-dot q">+N</span> משימות שמחכות לו בתור
      </div>
      {sel && (
        <div className="atl-detail">
          <b>{name(sel)}</b>
          {selItems.length === 0 ? <span className="muted"> · עוד לא עשה כלום בהפקה הזאת</span> : (
            <ul className="room-list">
              {selItems.map((i) => (
                <li key={i.id} className={`st-${i.status}`}>
                  {i.title}{i.shot ? ` · שוט ${i.shot}` : ""} · {ST[i.status] || i.status} · {dur((i.end || d.now) - i.start)}
                  {i.attempt > 1 ? ` · ניסיון ${i.attempt}` : ""}
                  {i.error && <div className="err-t">{i.error}</div>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
