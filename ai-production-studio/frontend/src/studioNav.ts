// Where the robots of the virtual studio can walk, and where each kind of work takes them.
// Plain data and small functions (no three.js), in the room's final coordinates (metres; x to the right along
// the back wall, z towards the viewer). The rooms are rectangles; doors are nodes that belong to two rooms;
// furniture is a list of rectangles a straight walk may not cross. route() finds the shortest way through
// the doors (Dijkstra over the door/corridor nodes).

export type P2 = [number, number];
type Rect = [number, number, number, number]; // x0, x1, z0, z1

export const ROOMS: Record<string, Rect> = {
  booth: [0, 3.6, 0, 3.2],
  film: [0, 3.6, 3.2, 6.3],
  control: [3.6, 9.8, 0, 6.3],
  corridor: [9.8, 11.0, 0, 6.3],
  lounge: [11.0, 14.6, 0, 3.7],
  edit: [11.0, 14.6, 3.7, 11.2],
  creative: [0, 11.0, 6.3, 11.2],
};

// furniture a robot walks around (a margin of a robot's half width is added in clear())
export const OBSTACLES: Rect[] = [
  [4.9, 8.5, 2.75, 3.75], // the console
  [4.05, 4.85, 2.95, 3.8], [8.5, 9.35, 2.95, 3.8], // its racks
  [2.0, 3.4, 0.3, 1.6], // drum kit
  [6.75, 8.05, 8.55, 9.85], // writers' round table
  [13.0, 13.85, 4.3, 5.7], [13.0, 13.85, 7.2, 8.6], [13.0, 13.85, 8.9, 10.3], // edit desks
  [11.9, 13.9, 0.3, 1.35], [12.4, 13.4, 1.55, 2.15], // sofa, coffee table
  [0, 1.0, 9.15, 10.45], // designer's desk
  [3.9, 4.75, 7.6, 8.35], // storyboard
  [13.75, 14.45, 0.1, 0.9], // the Mac rack
  [2.45, 3.05, 4.7, 5.3], // tripod
];

// door and corridor nodes: [x, z, rooms]
const NODES: [number, number, string[]][] = [
  [2.0, 2.6, ["booth"]],
  [3.6, 2.75, ["booth", "control"]], // booth door
  [4.1, 2.3, ["control"]], [4.2, 4.9, ["control"]], [6.7, 5.4, ["control"]], [8.9, 5.2, ["control"]],
  [9.5, 2.6, ["control"]], [7.6, 2.2, ["control"]], [5.6, 2.2, ["control"]],
  [9.05, 6.3, ["control", "creative"]], // control room front door
  [9.8, 1.9, ["control", "corridor"]], // control room side door
  [10.4, 1.9, ["corridor"]], [10.4, 4.4, ["corridor"]], [10.4, 6.3, ["corridor", "creative"]],
  [2.9, 6.3, ["film", "creative"]], // film room door
  [2.9, 5.7, ["film"]], [1.7, 4.2, ["film"]],
  [2.9, 7.0, ["creative"]], [5.6, 7.1, ["creative"]], [9.05, 7.0, ["creative"]], [10.4, 7.0, ["creative"]],
  [2.0, 8.6, ["creative"]], [6.0, 10.3, ["creative"]], [9.0, 9.4, ["creative"]],
  [10.4, 8.0, ["creative"]],
  [11.0, 8.0, ["creative", "edit"]], // edit room door
  [12.3, 8.0, ["edit"]], [12.3, 6.9, ["edit"]], [12.3, 4.4, ["edit"]], [12.3, 9.1, ["edit"]],
  [14.25, 6.45, ["edit"]], [14.25, 4.0, ["edit"]], [14.25, 10.6, ["edit"]], // behind the edit desks
  [11.75, 3.7, ["edit", "lounge"]], // lounge door
  [11.75, 2.7, ["lounge"]], [13.7, 2.4, ["lounge"]],
];

export function roomOf(p: P2): string {
  for (const [k, [x0, x1, z0, z1]] of Object.entries(ROOMS)) if (p[0] >= x0 && p[0] <= x1 && p[1] >= z0 && p[1] <= z1) return k;
  return "creative";
}

const M = 0.22; // half a robot
function blocked(x: number, z: number) {
  return OBSTACLES.some(([x0, x1, z0, z1]) => x > x0 - M && x < x1 + M && z > z0 - M && z < z1 + M);
}
// a straight walk from a to b that does not cross furniture (the ends themselves may stand close to it)
export function clear(a: P2, b: P2) {
  const d = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const n = Math.ceil(d / 0.08);
  for (let i = 1; i < n; i++) {
    const t = i / n;
    if (t * d < 0.4 || (1 - t) * d < 0.4) continue; // a robot may stand right next to furniture
    if (blocked(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)) return false;
  }
  return true;
}
const dist = (a: P2, b: P2) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const share = (a: string[], b: string[]) => a.some((r) => b.includes(r));

// the graph between nodes: same room and a clear line
const EDGES: number[][] = NODES.map(() => []);
NODES.forEach((a, i) => NODES.forEach((b, j) => {
  const doors = a[2].length > 1 && b[2].length > 1; // door to door would run along the wall line
  if (i < j && !doors && share(a[2], b[2]) && clear([a[0], a[1]], [b[0], b[1]])) { EDGES[i].push(j); EDGES[j].push(i); }
}));

// the way from a to b: a list of points to walk through, ending at b
export function route(a: P2, b: P2): P2[] {
  const ra = roomOf(a), rb = roomOf(b);
  if (ra === rb && clear(a, b)) return [b];
  const N = NODES.length;
  const S = N, T = N + 1; // start and target as extra nodes
  const pts: P2[] = [...NODES.map((n) => [n[0], n[1]] as P2), a, b];
  const adj = (i: number): number[] => {
    if (i === S) return NODES.map((n, k) => (n[2].includes(ra) && clear(a, [n[0], n[1]]) ? k : -1)).filter((k) => k >= 0);
    const out = i < N ? [...EDGES[i]] : [];
    if (i < N && NODES[i][2].includes(rb) && clear([NODES[i][0], NODES[i][1]], b)) out.push(T);
    return out;
  };
  const best = new Array(N + 2).fill(Infinity);
  const prev = new Array(N + 2).fill(-1);
  const done = new Array(N + 2).fill(false);
  best[S] = 0;
  for (;;) {
    let u = -1;
    for (let i = 0; i < N + 2; i++) if (!done[i] && best[i] < Infinity && (u < 0 || best[i] < best[u])) u = i;
    if (u < 0 || u === T) break;
    done[u] = true;
    for (const v of adj(u)) {
      const w = best[u] + dist(pts[u], pts[v]);
      if (w < best[v]) { best[v] = w; prev[v] = u; }
    }
  }
  if (best[T] === Infinity) return [b]; // no way found: walk straight (better than standing still)
  const out: P2[] = [];
  for (let v = T; v !== S && v >= 0; v = prev[v]) out.unshift(pts[v]);
  return out;
}

// ---------------------------------------------------------------- where work takes an agent
export const SPOTS = {
  macRack: { at: [14.15, 1.45] as P2, face: Math.PI },
  wallScreen: { at: [7.6, 2.15] as P2, face: Math.PI },
  consoleCentre: { at: [6.68, 4.45] as P2, face: Math.PI },
  mic: { at: [1.0, 1.9] as P2, face: Math.PI / 4 },
  camera: { at: [3.25, 5.0] as P2, face: -Math.PI / 2 },
  moodBoard: { at: [1.4, 9.8] as P2, face: -Math.PI / 2 },
  greenScreen: { at: [1.1, 4.75] as P2, face: Math.PI / 2 },
  loungeSofa: { at: [12.9, 2.55] as P2, face: Math.PI },
};

// coffee-break corners: two agents with nothing to do meet and talk, face to face
export const BREAKS: [{ at: P2; face: number }, { at: P2; face: number }][] = [
  [{ at: [12.2, 2.8], face: Math.PI / 2 }, { at: [13.55, 2.8], face: -Math.PI / 2 }], // the lounge, by the window
  [{ at: [2.35, 8.7], face: Math.PI / 2 }, { at: [3.55, 8.7], face: -Math.PI / 2 }], // the creative space
  [{ at: [10.4, 4.2], face: 0 }, { at: [10.4, 5.3], face: Math.PI }], // the corridor
];

export type Step = { at: P2; face?: number; anim: string; once?: boolean; hold?: number; carry?: boolean };
type Item = { lane: string; status: string; type?: string; kind?: string; title?: string; id: string; start: number };

// the steps an agent takes for the work it is doing now; null = its usual place and work
export function workSteps(lane: string, it: Item, home: { at: P2; face: number }): Step[] | null {
  const t = it.type || "";
  const at = (s: { at: P2; face: number }, anim = "Yes", extra: Partial<Step> = {}): Step => ({ at: s.at, face: s.face, anim, ...extra });
  if (lane === "video_operator" && (t === "render_take" || t === "talking_short")) {
    // walks to the Mac in the lounge, starts the render, goes back to the camera on the set
    return [at(SPOTS.macRack, "Punch", { once: true }), at(SPOTS.macRack, "Yes", { hold: 1.2 }), at(SPOTS.camera, "Idle")];
  }
  if (lane === "sound_editor") {
    if (t === "analyze_audio") return [at(SPOTS.consoleCentre, "Yes")];
    return [at(SPOTS.mic, "Yes")];
  }
  if (lane === "visual" && t === "animatic") return [at(SPOTS.wallScreen, "Yes")];
  if (lane === "visual" && t === "describe_refs") return [at(SPOTS.moodBoard, "Yes")];
  if (lane === "reviewer") return [at(SPOTS.wallScreen, "Yes", { hold: 6 }), at(home, "Yes")];
  if (lane === "delivery" && t === "render_film") return [at(home, "Yes")];
  return null;
}

// ---------------------------------------------------------------- a simulated production for the room
// The "demo" button plays this in the room only (no project, no queue): ~70 seconds from the plan to the
// delivered film, so every agent can be seen walking to its work, handing results on, and the party at the end.
const DEMO: [string, string, string, string, number, number][] = [
  // lane, kind, type, title, start, end (seconds)
  ["producer", "agent", "", "מתכנן את ההפקה", 0, 6],
  ["preprod", "agent", "", "מפרק לשוטים", 6, 12],
  ["writer", "agent", "", "כותב תסריט", 9, 16],
  ["director", "agent", "", "בונה סטוריבורד", 12, 21],
  ["prompt_engineer", "agent", "", "כותב פרומפטים לשוטים", 16, 22],
  ["sound_editor", "job", "analyze_audio", "מנתח את השיר", 18, 25],
  ["visual", "job", "look_image", "מעצב פריים פתיחה", 20, 28],
  ["sound_editor", "job", "transcribe_lyrics", "מקליט ומתמלל מילים", 26, 32],
  ["reviewer", "agent", "", "בודק שהתוכנית עונה לבקשה", 26, 33],
  ["video_operator", "job", "render_take", "מרנדר שוט 1", 33, 43],
  ["qc", "job", "qc_take", "בודק את שוט 1", 43, 47],
  ["video_analyst", "job", "analyze_video", "מנתח את התנועה", 44, 50],
  ["video_operator", "job", "render_take", "מרנדר שוט 2", 47, 56],
  ["qc", "job", "qc_take", "בודק את שוט 2", 56, 59],
  ["film_editor", "job", "render_preview", "עורך את הסרט", 59, 65],
  ["delivery", "job", "render_film", "מייצא את הסרט הסופי", 65, 71],
];
export const DEMO_LEN = 72;
export function demoActivity(t: number, run: string, names: Record<string, string>) {
  const base = 1_000_000;
  const now = base + t;
  const items = DEMO.filter((x) => x[4] <= t).map(([lane, kind, type, title, a, b], i) => ({
    id: `${run}-${i}`, lane, kind, type, title, start: base + a,
    end: b <= t ? base + b : null, status: b <= t ? "done" : "running", error: "",
  }));
  const done = t >= DEMO_LEN;
  const lanes = [...new Set(DEMO.map((x) => x[0]))].map((id) => ({
    id, name: names[id] || id, queued: DEMO.filter((x) => x[0] === id && x[4] > t).length ? 0 : 0,
    busy: items.some((i) => i.lane === id && i.status === "running"),
  }));
  const pct = Math.min(99, Math.round((t / DEMO_LEN) * 100));
  const stage = [...DEMO].reverse().find((x) => x[4] <= t);
  return {
    now, t0: base, t1: now, items, lanes, stages: [], name: "הדגמה",
    progress: done ? { state: "done", percent: 100 } : { state: "running", percent: pct, stage_label: stage ? stage[3] : "מתחיל" },
  };
}

// ---------------------------------------------------------------- the recordings (see StudioRoom3D)
export type RoomMode = "auto" | "live" | "rec";
const CLIP_OF: Record<string, string> = {
  producer: "plan", preprod: "plan", writer: "plan", director: "plan", prompt_engineer: "plan", reviewer: "plan",
  sound_editor: "sound", visual: "sound", video_operator: "render", video_analyst: "render",
  qc: "edit", film_editor: "edit", delivery: "edit",
};
export function clipFor(d: any): string {
  const st = d?.progress?.state;
  if (st === "done") return "party";
  const cur = (d?.items || []).filter((i: any) => i.status === "running" && i.kind !== "turn_wait").sort((a: any, b: any) => b.start - a.start)[0];
  if (cur && CLIP_OF[cur.lane]) return CLIP_OF[cur.lane];
  return st === "running" || st === "waiting" ? "plan" : "idle";
}

export const CLIPS = ["idle", "plan", "sound", "render", "edit", "party"];
