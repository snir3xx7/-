// The virtual studio's robots walk through doors only: every route between any two work places stays out of
// the walls (except at their doors) and out of the furniture. Run: node tests/studio_nav_test.js
// (bundles frontend/src/studioNav.ts with the esbuild that comes with Vite).
const path = require("path"), fs = require("fs"), os = require("os");
const { execFileSync } = require("child_process");
const FE = path.join(__dirname, "..", "frontend");
const out = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "nav-")), "nav.js");
execFileSync(path.join(FE, "node_modules", ".bin", "esbuild"), [path.join(FE, "src", "studioNav.ts"), "--bundle", "--format=cjs", "--platform=node", `--outfile=${out}`]);
const nav = require(out);
// walls as built in StudioRoom3D (final coordinates): [x0, z0, x1, z1, doors along as [from, to] in world units]
const WALLS = [
  [0, 3.2, 3.6, 3.2, []], [3.6, 0, 3.6, 2.25, []], [3.6, 3.2, 3.6, 6.3, []],
  [0, 6.3, 3.6, 6.3, [[2.4, 3.4]]], [3.6, 6.3, 9.8, 6.3, [[8.6, 9.5]]], [9.8, 0, 9.8, 6.3, [[1.4, 2.4]]],
  [11, 0, 11, 3.7, []], [11, 3.7, 14.6, 3.7, [[11.3, 12.2]]], [11, 3.7, 11, 11.2, [[7.5, 8.5]]],
];
function crossesWall(a, b) {
  for (const [x0, z0, x1, z1, doors] of WALLS) {
    const vertical = x0 === x1;
    const c = vertical ? x0 : z0;
    const pa = vertical ? a[0] : a[1], pb = vertical ? b[0] : b[1];
    if ((pa - c) * (pb - c) >= 0) continue; // same side (or on it)
    const t = (c - pa) / (pb - pa);
    const along = vertical ? a[1] + (b[1] - a[1]) * t : a[0] + (b[0] - a[0]) * t;
    const lo = vertical ? z0 : x0, hi = vertical ? z1 : x1;
    if (along < lo || along > hi) continue;
    if (doors.some(([d0, d1]) => along > d0 + 0.15 && along < d1 - 0.15)) continue;
    return `wall ${x0},${z0}-${x1},${z1} at ${along.toFixed(2)}`;
  }
  return "";
}
const places = {
  booth_mic: [1.0, 1.9], editor: [6.0, 4.5], producer: [7.35, 4.55], director: [5.1, 8.6], camera: [3.25, 5.0],
  designer: [1.4, 9.8], writer1: [6.55, 9.05], writer2: [7.45, 10.05], writer3: [8.25, 8.9], reviewer: [12.0, 2.3],
  analyst: [14.15, 5.0], qc: [14.15, 7.9], delivery: [14.15, 9.6], mac: nav.SPOTS.macRack.at, wall: nav.SPOTS.wallScreen.at,
  console: nav.SPOTS.consoleCentre.at, party: [2.9, 9.55], green: nav.SPOTS.greenScreen.at,
};
nav.BREAKS.forEach((pair, i) => pair.forEach((p, j) => { places[`break${i}${j}`] = p.at; }));
let bad = 0, n = 0;
for (const [ka, a] of Object.entries(places)) for (const [kb, b] of Object.entries(places)) {
  if (ka === kb) continue;
  n++;
  const pts = [a, ...nav.route(a, b)];
  const last = pts[pts.length - 1];
  if (Math.hypot(last[0] - b[0], last[1] - b[1]) > 1e-6) { bad++; console.log("FAIL does not end at the goal", ka, kb); continue; }
  for (let i = 1; i < pts.length; i++) {
    const w = crossesWall(pts[i - 1], pts[i]);
    if (w) { bad++; console.log("FAIL", ka, "→", kb, "crosses", w, JSON.stringify(pts)); break; }
    if (!nav.clear(pts[i - 1], pts[i])) { bad++; console.log("FAIL", ka, "→", kb, "walks through furniture", JSON.stringify([pts[i - 1], pts[i]])); break; }
  }
}
console.log(`${n - bad}/${n} routes OK`);
// the room's recordings: the right one for the work going on, and every one of them is there
const run = (lane, extra = {}) => ({ progress: { state: "running" }, items: [{ id: "1", lane, status: "running", start: 5, ...extra }] });
const cases = [
  [run("video_operator"), "render"], [run("writer"), "plan"], [run("sound_editor"), "sound"], [run("qc"), "edit"],
  [{ progress: { state: "done" }, items: [] }, "party"], [{ progress: { state: "" }, items: [] }, "idle"], [null, "idle"],
  [{ progress: { state: "waiting" }, items: [] }, "plan"],
  [{ progress: { state: "running" }, items: [{ id: "a", lane: "writer", status: "running", start: 1 }, { id: "b", lane: "delivery", status: "running", start: 9 }] }, "edit"],
];
for (const [d, want] of cases) {
  const got = nav.clipFor(d);
  if (got !== want) { bad++; console.log("FAIL clipFor", JSON.stringify(d), "gave", got, "not", want); }
}
// (the update ZIP carries them only in frontend/dist; a git checkout has them in frontend/public too)
const CLIPDIRS = [path.join(FE, "public", "studio3d", "clips"), path.join(FE, "dist", "studio3d", "clips")].filter((d) => fs.existsSync(d));
if (!CLIPDIRS.length) { bad++; console.log("FAIL no recordings folder"); }
for (const dir of CLIPDIRS) for (const c of nav.CLIPS) for (const ext of ["mp4", "webm", "jpg"]) {
  const f = path.join(dir, `${c}.${ext}`);
  if (!fs.existsSync(f) || fs.statSync(f).size < 10000) { bad++; console.log("FAIL missing recording", f); }
}
const recorder = fs.readFileSync(path.join(__dirname, "..", "tools", "record_room.js"), "utf8");
for (const c of nav.CLIPS) if (!new RegExp(`\\b${c}: \\{`).test(recorder)) { bad++; console.log("FAIL the recorder does not make", c); }
console.log(bad ? "FAILED" : "recordings OK");
process.exit(bad ? 1 : 0);
