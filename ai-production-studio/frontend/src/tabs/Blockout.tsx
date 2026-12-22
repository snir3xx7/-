import React, { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import type { TabProps } from "../pages/Project";
import { Empty, run, toast } from "../ui";
import { MOVE } from "./Board";

// Grey blockout: a rough 3D sketch of every shot (people = striped capsules, cars and props = grey boxes),
// drawn here in the browser from a small scene description. Changing it costs nothing; only the camera,
// placement and timing are decided here, never the look.

export const MOVE_HE: Record<string, string> = {
  Static: "סטטית", "Slow dolly-in": "התקרבות איטית", "Dolly-out": "התרחקות", "Pan left": "פאן שמאלה",
  "Pan right": "פאן ימינה", "Tilt up": "הטיה למעלה", "Tilt down": "הטיה למטה", Tracking: "מעקב",
  Handheld: "מצלמה ביד", "Crane up": "עלייה (קריין)", Orbit: "סיבוב סביב",
};
const KIND_HE: Record<string, string> = { person: "אדם (קפסולה)", car: "רכב", prop: "חפץ" };

type V = [number, number, number];
const sub = (a: V, b: V): V => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a: V, b: V) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: V, b: V): V => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a: V): V => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const rad = (d: number) => (d * Math.PI) / 180;
const LIGHT = norm([0.4, 1, 0.3]);

function shade(hex: string, k: number) {
  const n = parseInt(hex.slice(1), 16);
  const c = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((x) => Math.round(Math.min(255, x * k)));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

export function objAt(o: any, p: number) {
  return { x: lerp(o.x, o.to_x, p), z: lerp(o.z, o.to_z, p) };
}

/** Camera position and aim for one moment of a shot (p = 0..1 through the shot). */
export function cameraAt(scene: any, p: number) {
  const c = scene.camera;
  const a = c.speed; // how far the move goes
  const lead = scene.objects[0];
  const follow = c.move === "Tracking" || c.move === "Orbit";
  const f = lead ? objAt(lead, follow ? p : 0) : { x: 0, z: 0 };
  let d = c.distance, h = c.height, yaw = rad(c.yaw), aim = c.aim_height;
  if (c.move === "Slow dolly-in") d *= 1 - 0.35 * Math.min(a, 2.5) * p;
  if (c.move === "Dolly-out") d *= 1 + 0.6 * a * p;
  if (c.move === "Crane up") h += 3 * a * p;
  if (c.move === "Orbit") yaw += rad(70 * a * p);
  const pos: V = [f.x + d * Math.sin(yaw), h, f.z - d * Math.cos(yaw)];
  let target: V = [f.x, aim, f.z];
  if (c.move === "Pan left" || c.move === "Pan right") {
    const turn = rad(25 * a * p) * (c.move === "Pan left" ? 1 : -1);
    const v = sub(target, pos);
    target = [pos[0] + v[0] * Math.cos(turn) - v[2] * Math.sin(turn), target[1], pos[2] + v[0] * Math.sin(turn) + v[2] * Math.cos(turn)];
  }
  if (c.move === "Tilt up") target = [target[0], target[1] + d * 0.45 * a * p, target[2]];
  if (c.move === "Tilt down") target = [target[0], target[1] - d * 0.45 * a * p, target[2]];
  if (c.move === "Handheld") {
    const t = p * 40;
    pos[0] += 0.04 * Math.sin(t * 1.3) + 0.02 * Math.sin(t * 3.1);
    pos[1] += 0.03 * Math.sin(t * 1.7 + 1);
    target[0] += 0.03 * Math.sin(t * 0.9 + 2);
  }
  return { pos, target, lens: c.lens, roll: c.roll };
}

/** Draw one frame of a shot. Simple painter's algorithm: no textures, no lights beyond flat shading. */
/** depth = draw a depth map instead (near = light, far = dark): the guide video the video engine follows. */
export function drawFrame(ctx: CanvasRenderingContext2D, W: number, H: number, scene: any, p: number, label?: string, depth = false) {
  const cam = cameraAt(scene, p);
  const f = norm(sub(cam.target, cam.pos));
  const up: V = Math.abs(f[1]) > 0.98 ? [0, 0, 1] : [0, 1, 0];
  const r = norm(cross(up, f));
  const u = cross(f, r);
  const fpx = (cam.lens / 36) * W;
  const toCam = (P: V): V => { const v = sub(P, cam.pos); return [dot(v, r), dot(v, u), dot(v, f)]; };
  const proj = (c: V) => [W / 2 + (c[0] * fpx) / c[2], H / 2 - (c[1] * fpx) / c[2]];
  const NEAR = 0.1;

  ctx.save();
  ctx.clearRect(0, 0, W, H);
  ctx.translate(W / 2, H / 2);
  ctx.rotate(rad(cam.roll));
  ctx.translate(-W / 2, -H / 2);
  // sky and ground
  const hd = norm([f[0], 0, f[2]]);
  const hc = toCam([cam.pos[0] + hd[0] * 1000, cam.pos[1], cam.pos[2] + hd[2] * 1000]);
  let horizon = hc[2] > 1 ? H / 2 - (hc[1] * fpx) / hc[2] : f[1] < 0 ? -H : 2 * H;
  horizon = Math.max(-H, Math.min(2 * H, horizon));
  const grey = (z: number) => { const g = Math.round(255 * Math.max(0.06, Math.min(1, 1 - (z - 0.5) / 25))); return `rgb(${g},${g},${g})`; };
  if (depth) {
    ctx.fillStyle = "#000";
    ctx.fillRect(-W, -H, 3 * W, 3 * H);
    const gr = ctx.createLinearGradient(0, Math.max(horizon, -H), 0, H);
    gr.addColorStop(0, "#000");
    gr.addColorStop(1, grey(Math.max(0.5, cam.pos[1] / Math.max(0.05, -f[1] + 0.25))));
    ctx.fillStyle = gr;
    ctx.fillRect(-W, horizon, 3 * W, 3 * H);
  } else {
    const sky = ctx.createLinearGradient(0, horizon - H, 0, horizon);
    sky.addColorStop(0, "#5b6170");
    sky.addColorStop(1, "#9ea3ad");
    ctx.fillStyle = sky;
    ctx.fillRect(-W, -H, 3 * W, 3 * H);
    ctx.fillStyle = "#6f7279";
    ctx.fillRect(-W, horizon, 3 * W, 3 * H);
  }
  // grid every 2 m
  ctx.strokeStyle = "rgba(255,255,255,0.13)";
  ctx.lineWidth = 1;
  const seg = (a: V, b: V) => {
    let A = toCam(a), B = toCam(b);
    if (A[2] < NEAR && B[2] < NEAR) return;
    if (A[2] < NEAR || B[2] < NEAR) {
      const t = (NEAR - A[2]) / (B[2] - A[2]);
      const C: V = [lerp(A[0], B[0], t), lerp(A[1], B[1], t), NEAR];
      if (A[2] < NEAR) A = C; else B = C;
    }
    const [x1, y1] = proj(A), [x2, y2] = proj(B);
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
  };
  for (let k = -40; k <= 40 && !depth; k += 2) {
    seg([k, 0, -40], [k, 0, 40]);
    seg([-40, 0, k], [40, 0, k]);
  }

  // objects -> drawable pieces with a depth
  const items: { z: number; draw: () => void }[] = [];
  const box = (cx: number, cz: number, y0: number, w: number, h: number, l: number, ang: number, color: string) => {
    const cs = Math.cos(ang), sn = Math.sin(ang);
    const pt = (dx: number, dy: number, dz: number): V => [cx + dx * cs + dz * sn, y0 + dy, cz - dx * sn + dz * cs];
    const v = [[-1, 0, -1], [1, 0, -1], [1, 0, 1], [-1, 0, 1], [-1, 1, -1], [1, 1, -1], [1, 1, 1], [-1, 1, 1]]
      .map(([a, b, c]) => pt((a * w) / 2, b * h, (c * l) / 2));
    const faces = [[0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7], [4, 5, 6, 7]];
    for (const fc of faces) {
      const P = fc.map((i) => v[i]);
      const cc = P.map(toCam);
      if (cc.some((c) => c[2] < NEAR)) continue;
      const n = norm(cross(sub(P[3], P[0]), sub(P[1], P[0]))); // outward
      const mid: V = [P.reduce((s, q) => s + q[0], 0) / 4, P.reduce((s, q) => s + q[1], 0) / 4, P.reduce((s, q) => s + q[2], 0) / 4];
      if (dot(n, sub(cam.pos, mid)) <= 0) continue; // facing away
      const k = 0.55 + 0.45 * Math.max(0, dot(n, LIGHT));
      const pts = cc.map(proj);
      const zc = toCam(mid)[2];
      items.push({
        z: zc,
        draw: () => {
          ctx.beginPath();
          pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
          ctx.closePath();
          ctx.fillStyle = depth ? grey(zc) : shade(color, k);
          ctx.fill();
          if (!depth) {
            ctx.strokeStyle = "rgba(0,0,0,0.25)";
            ctx.stroke();
          }
        },
      });
    }
  };
  for (const o of scene.objects) {
    const at = objAt(o, p);
    const moving = Math.hypot(o.to_x - o.x, o.to_z - o.z) > 0.05;
    const ang = moving ? Math.atan2(o.to_x - o.x, o.to_z - o.z) : rad(o.rot);
    // shadow
    const sh = Array.from({ length: 10 }, (_, i) => {
      const a = (i / 10) * Math.PI * 2, rr = o.kind === "car" ? 1.6 : o.kind === "prop" ? 0.7 : 0.35;
      return toCam([at.x + Math.cos(a) * rr, 0.01, at.z + Math.sin(a) * rr]);
    });
    if (!depth && sh.every((c) => c[2] > NEAR)) {
      const pts = sh.map(proj);
      items.push({ z: 1e6, draw: () => { ctx.beginPath(); pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y))); ctx.fillStyle = "rgba(0,0,0,0.25)"; ctx.fill(); } });
    }
    if (o.kind === "car") {
      box(at.x, at.z, 0.25, 1.9, 0.75, 4.5, ang, o.color);
      box(at.x - Math.sin(ang) * 0.3, at.z - Math.cos(ang) * 0.3, 1.0, 1.7, 0.5, 2.3, ang, "#8d9097");
    } else if (o.kind === "prop") {
      box(at.x, at.z, 0, 1, 1, 1, ang, o.color);
    } else {
      const R = 0.25;
      const a = toCam([at.x, R, at.z]), b = toCam([at.x, 1.8 - R, at.z]);
      if (a[2] < NEAR || b[2] < NEAR) continue;
      const [x1, y1] = proj(a), [x2, y2] = proj(b);
      const w = (2 * R * fpx) / ((a[2] + b[2]) / 2);
      items.push({
        z: (a[2] + b[2]) / 2,
        draw: () => {
          ctx.lineCap = "round";
          if (depth) {
            ctx.strokeStyle = grey((a[2] + b[2]) / 2);
            ctx.lineWidth = w;
            ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
            return;
          }
          ctx.strokeStyle = "rgba(0,0,0,0.35)";
          ctx.lineWidth = w + 2;
          ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
          ctx.strokeStyle = o.color;
          ctx.lineWidth = w;
          ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
          // stripes, so the model reads it as a stand-in, not a costume
          const dx = x2 - x1, dy = y2 - y1, L = Math.hypot(dx, dy) || 1, nx = -dy / L, ny = dx / L;
          ctx.strokeStyle = "rgba(255,255,255,0.75)";
          ctx.lineWidth = Math.max(1, w * 0.12);
          ctx.lineCap = "butt";
          for (let i = 1; i <= 4; i++) {
            const t = i / 5, cx = x1 + dx * t, cy = y1 + dy * t, hw = w * 0.48;
            ctx.beginPath(); ctx.moveTo(cx - nx * hw, cy - ny * hw); ctx.lineTo(cx + nx * hw, cy + ny * hw); ctx.stroke();
          }
          if (o.label && w > 6) {
            ctx.fillStyle = "#fff";
            ctx.font = "12px system-ui";
            ctx.textAlign = "center";
            ctx.fillText(o.label, x2, y2 - w * 0.7 - 4);
          }
        },
      });
    }
  }
  items.sort((a, b) => b.z - a.z).forEach((it) => it.draw());
  ctx.restore();
  if (label) {
    ctx.fillStyle = "rgba(0,0,0,0.55)";
    ctx.fillRect(8, 8, Math.min(W - 16, 12 + label.length * 7.2), 22);
    ctx.fillStyle = "#fff";
    ctx.font = "13px system-ui";
    ctx.textAlign = "left";
    ctx.fillText(label, 14, 24);
  }
}

/** Record one shot's sketch as a depth video, in real time (the length of the shot plus the take's spare second). */
export async function recordGuide(scene: any, duration: number, aspect: string): Promise<Blob> {
  const R = ratio(aspect);
  const W = Math.round((R >= 1 ? 512 : 512 * R) / 2) * 2, H = Math.round((R >= 1 ? 512 / R : 512) / 2) * 2;
  const c = document.createElement("canvas");
  c.width = W;
  c.height = H;
  const ctx = c.getContext("2d")!;
  const stream = (c as any).captureStream(24) as MediaStream;
  const mime = ["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"].find((m) => (window as any).MediaRecorder?.isTypeSupported(m));
  if (!mime) throw new Error("הדפדפן לא יודע להקליט וידאו");
  const rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 3_000_000 });
  const chunks: Blob[] = [];
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  const stopped = new Promise((r) => (rec.onstop = r));
  const total = duration + 1; // the take has a spare second; the edit starts it up to 0.4 s in
  const at = (t: number) => Math.max(0, Math.min(1, (t - 0.4) / duration));
  drawFrame(ctx, W, H, scene, 0, undefined, true);
  rec.start(250);
  const t0 = performance.now();
  await new Promise<void>((done) => {
    const tick = () => {
      const t = (performance.now() - t0) / 1000;
      drawFrame(ctx, W, H, scene, at(t), undefined, true);
      if (t < total + 0.1) setTimeout(tick, 1000 / 30); else done();
    };
    tick();
  });
  rec.stop();
  await stopped;
  stream.getTracks().forEach((t) => t.stop());
  return new Blob(chunks, { type: "video/webm" });
}

export async function uploadGuide(pid: string, sid: string, blob: Blob, duration: number) {
  const fd = new FormData();
  fd.append("file", blob, `${sid}.webm`);
  fd.append("duration", String(duration + 1));
  const r = await fetch(`/api/projects/${pid}/shots/${sid}/blockout/guide`, { method: "POST", body: fd, credentials: "same-origin" });
  if (!r.ok) throw new Error((await r.json().catch(() => ({})))?.error || `שגיאה ${r.status}`);
  return r.json();
}

function ratio(aspect: string) {
  const [a, b] = (aspect || "16:9").split(":").map(Number);
  return a > 0 && b > 0 ? a / b : 16 / 9;
}

/** Top view: where everyone starts (dot), where they end (arrow) and where the camera stands. Drag to move. */
function TopView({ scene, onChange, disabled }: { scene: any; onChange: (s: any) => void; disabled?: boolean }) {
  const S = 220, M = 12; // metres shown each side of the centre
  const sx = (x: number) => S / 2 + (x / M) * (S / 2);
  const sz = (z: number) => S / 2 - (z / M) * (S / 2);
  const [drag, setDrag] = useState<{ i: number; end: boolean } | null>(null);
  const ref = useRef<SVGSVGElement>(null);
  const cam = cameraAt(scene, 0);
  const move = (e: React.PointerEvent) => {
    if (!drag || !ref.current) return;
    const b = ref.current.getBoundingClientRect();
    const x = Math.round(((((e.clientX - b.left) / b.width) * S - S / 2) / (S / 2)) * M * 10) / 10;
    const z = Math.round((-(((e.clientY - b.top) / b.height) * S - S / 2) / (S / 2)) * M * 10) / 10;
    const objects = scene.objects.map((o: any, i: number) => {
      if (i !== drag.i) return o;
      if (drag.end) return { ...o, to_x: x, to_z: z };
      const moved = Math.hypot(o.to_x - o.x, o.to_z - o.z) > 0.05;
      return moved ? { ...o, x, z } : { ...o, x, z, to_x: x, to_z: z };
    });
    onChange({ ...scene, objects });
  };
  return (
    <svg ref={ref} viewBox={`0 0 ${S} ${S}`} className="bo-top" onPointerMove={move} onPointerUp={() => setDrag(null)} onPointerLeave={() => setDrag(null)}>
      {Array.from({ length: 13 }, (_, i) => (
        <g key={i} stroke="#ffffff14">
          <line x1={sx(-M + i * 2)} y1={0} x2={sx(-M + i * 2)} y2={S} />
          <line x1={0} y1={sz(-M + i * 2)} x2={S} y2={sz(-M + i * 2)} />
        </g>
      ))}
      <line x1={sx(cam.pos[0])} y1={sz(cam.pos[2])} x2={sx(cam.target[0])} y2={sz(cam.target[2])} stroke="#5aa0ff" strokeDasharray="3 3" />
      <rect x={sx(cam.pos[0]) - 6} y={sz(cam.pos[2]) - 5} width={12} height={10} rx={2} fill="#5aa0ff" />
      {scene.objects.map((o: any, i: number) => {
        const moved = Math.hypot(o.to_x - o.x, o.to_z - o.z) > 0.05;
        return (
          <g key={i}>
            {moved && <line x1={sx(o.x)} y1={sz(o.z)} x2={sx(o.to_x)} y2={sz(o.to_z)} stroke={o.color} strokeWidth={2} markerEnd="url(#bo-arrow)" />}
            <circle cx={sx(o.x)} cy={sz(o.z)} r={o.kind === "car" ? 8 : 6} fill={o.color} stroke="#000" style={{ cursor: disabled ? "default" : "grab" }}
              onPointerDown={(e) => { if (!disabled) { (e.target as Element).setPointerCapture?.(e.pointerId); setDrag({ i, end: false }); } }}>
              <title>{o.label || KIND_HE[o.kind]} — גרור כדי להזיז</title>
            </circle>
            <circle cx={sx(o.to_x)} cy={sz(o.to_z)} r={4} fill="none" stroke={o.color} strokeWidth={2} style={{ cursor: disabled ? "default" : "grab" }}
              onPointerDown={(e) => { if (!disabled) { (e.target as Element).setPointerCapture?.(e.pointerId); setDrag({ i, end: true }); } }}>
              <title>לאן מגיע בסוף השוט — גרור</title>
            </circle>
          </g>
        );
      })}
      <defs>
        <marker id="bo-arrow" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="5" markerHeight="5" orient="auto">
          <path d="M0,0 L6,3 L0,6 z" fill="#fff" />
        </marker>
      </defs>
    </svg>
  );
}

function Slider({ label, value, min, max, step, unit, onChange, disabled }: any) {
  return (
    <label className="bo-slider">
      <span>{label}</span>
      <input type="range" min={min} max={max} step={step} value={value} disabled={disabled} onChange={(e) => onChange(Number(e.target.value))} />
      <b className="ltr">{value}{unit}</b>
    </label>
  );
}

export default function BlockoutTab({ pid, doc }: TabProps) {
  const [data, setData] = useState<any>(null);
  const [drafts, setDrafts] = useState<Record<string, any>>({});
  const [sel, setSel] = useState<string>("");
  const [playing, setPlaying] = useState(false);
  const [all, setAll] = useState(true);
  const [words, setWords] = useState("");
  const [busy, setBusy] = useState(false);
  const [depthView, setDepthView] = useState(false);
  const [gstat, setGstat] = useState<any>(null);
  const [pending, setPending] = useState<any>(null);
  const [progress, setProgress] = useState("");
  const canvas = useRef<HTMLCanvasElement>(null);
  const clock = useRef({ t: 0, last: 0 });
  const load = () => api.get(`/api/projects/${pid}/blockout`).then((d) => { setData(d); setSel((s) => s || d.shots[0]?.id || ""); });
  useEffect(() => { load(); }, [pid, doc._version]);
  useEffect(() => { api.get("/api/blockout/guide-status").then(setGstat).catch(() => setGstat({ ok: false })); }, []);
  useEffect(() => {
    api.get(`/api/approvals?project_id=${pid}&status=pending`)
      .then((l: any[]) => setPending((l || []).find((a) => a.kind === "blockout") || null)).catch(() => {});
  }, [pid, doc._version]);

  const shots: any[] = useMemo(() => (data?.shots || []).map((s: any) => ({ ...s, scene: drafts[s.id] || s.scene })), [data, drafts]);
  const cur = shots.find((s) => s.id === sel);
  const total = shots.reduce((a, s) => a + s.duration, 0);
  const R = ratio(data?.aspect);
  const W = R >= 1 ? 720 : Math.round(460 * R), H = R >= 1 ? Math.round(720 / R) : 460;

  // which shot and where in it, for a time on the whole film (or the selected shot only)
  const locate = (t: number) => {
    if (!all && cur) return { s: cur, p: Math.min(1, t / cur.duration) };
    let acc = 0;
    for (const s of shots) {
      if (t < acc + s.duration) return { s, p: (t - acc) / s.duration };
      acc += s.duration;
    }
    return { s: shots[shots.length - 1], p: 1 };
  };
  const paint = () => {
    const ctx = canvas.current?.getContext("2d");
    if (!ctx || !shots.length) return;
    const { s, p } = locate(clock.current.t);
    if (!s) return;
    drawFrame(ctx, W, H, s.scene, p, `${s.id} · ${MOVE_HE[s.scene.camera.move] || s.scene.camera.move} · ${(p * s.duration).toFixed(1)}/${s.duration}s`, depthView);
  };
  const paintRef = useRef(paint);
  paintRef.current = paint;   // a delayed redraw always uses the latest sketch and view
  const repaint = () => requestAnimationFrame(() => paintRef.current());
  useEffect(() => {
    if (!playing) { paint(); return; }
    let id = 0;
    clock.current.last = performance.now();
    const tick = (now: number) => {
      const len = all ? total : cur?.duration || 1;
      clock.current.t += (now - clock.current.last) / 1000;
      clock.current.last = now;
      if (clock.current.t >= len) clock.current.t = 0;
      if (all) { const { s } = locate(clock.current.t); if (s && s.id !== sel) setSel(s.id); }
      paint();
      id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  });

  if (!data) return <div className="muted">טוען סקיצה…</div>;
  if (!shots.length) return <Empty>אין שוטים עדיין. אחרי שיש לוח שוטים, כאן רואים סקיצה אפורה של כל שוט.</Empty>;

  const startOf = (id: string) => { let acc = 0; for (const s of shots) { if (s.id === id) return acc; acc += s.duration; } return 0; };
  const pick = (id: string) => { setSel(id); clock.current.t = all ? startOf(id) : 0; repaint(); };
  const scene = cur?.scene;
  const dirty = cur && !!drafts[cur.id];
  const setScene = (sc: any) => { if (cur) { setDrafts({ ...drafts, [cur.id]: sc }); repaint(); } };
  const setCam = (k: string, v: any) => setScene({ ...scene, camera: { ...scene.camera, [k]: v } });
  const setObj = (i: number, k: string, v: any) => setScene({ ...scene, objects: scene.objects.map((o: any, j: number) => (j === i ? { ...o, [k]: v } : o)) });
  // the depth video that guides the video engine (only when LTX can use it: otherwise the camera goes in words)
  const makeGuides = async (list: any[]) => {
    for (let i = 0; i < list.length; i++) {
      const s = list[i];
      setProgress(`מכין סרטון מדריך ${i + 1}/${list.length} (${s.id})…`);
      const blob = await recordGuide(s.scene, s.duration, data.aspect);
      await uploadGuide(pid, s.id, blob, s.duration);
    }
    setProgress("");
  };
  const save = async () => {
    if (!cur) return;
    const r = await run(api.post(`/api/projects/${pid}/shots/${cur.id}/blockout`, { scene }), "הסקיצה נשמרה. המצלמה שלה תיכתב בפרומפט של השוט.");
    if (r) {
      const d = { ...drafts }; delete d[cur.id]; setDrafts(d);
      if (gstat?.ok) await run(makeGuides([{ ...cur, scene: r.scene }]), "סרטון המדריך מוכן");
      load();
    }
  };
  const approveAll = async () => {
    if (!pending) return;
    if (Object.keys(drafts).length && !confirm("יש שינויים שלא נשמרו. לאשר בלי אותם?")) return;
    setBusy(true);
    try {
      for (const s of data.shots) {
        if (!s.saved && !s.locked) await api.post(`/api/projects/${pid}/shots/${s.id}/blockout`, { scene: s.scene });
      }
      if (gstat?.ok) {
        const fresh = await api.get(`/api/projects/${pid}/blockout`);
        await makeGuides(fresh.shots.filter((s: any) => !s.guide && !s.locked));
      }
      await api.post(`/api/approvals/${pending.id}/decide`, { approve: true, note: "הסקיצה אושרה במסך הסקיצה" });
      setPending(null);
      toast("הסקיצה אושרה. ההפקה ממשיכה לרינדור.");
      load();
    } catch (e: any) {
      toast(e?.message || String(e), "err");
    } finally {
      setBusy(false);
      setProgress("");
    }
  };
  const reset = async () => {
    if (!cur) return;
    await run(api.post(`/api/projects/${pid}/shots/${cur.id}/blockout/reset`), "חזרה לסקיצה שנבנתה מהשוט");
    const d = { ...drafts }; delete d[cur.id]; setDrafts(d); load();
  };
  const change = async () => {
    if (!cur || !words.trim()) return;
    setBusy(true);
    try {
      const r: any = await run(api.post(`/api/projects/${pid}/shots/${cur.id}/blockout/change`, { text: words }));
      if (r) {
        const d = { ...drafts }; delete d[cur.id]; setDrafts(d); setWords("");
        toast(r.source === "model" ? "המודל עדכן את הסקיצה" : r.understood?.length ? "עודכן לפי מילים מוכרות (אין מודל שיחה מחובר)" : "לא הבנתי מה לשנות. נסה מילים כמו: נמוך, קרוב, איטי, מהצד", r.source === "rules" && !r.understood?.length ? "err" : "ok");
        load();
      }
    } finally { setBusy(false); }
  };
  const locked = !!cur?.locked;

  return (
    <div className="blockout">
      {pending && (
        <div className="bo-approve">
          <span>⏸ <b>ההפקה מחכה לאישור הסקיצה.</b> צפה בשוטים, תקן מה שצריך ואשר. שוטים שלא שינית ייכנסו כמו שהם.</span>
          <button className="primary" disabled={busy} onClick={approveAll}>{busy ? progress || "מאשר…" : "✅ אשר סקיצה והתחל לרנדר"}</button>
        </div>
      )}
      <div className="note">
        <b>סקיצה אפורה.</b> כאן מביימים את המצלמה לפני שמרנדרים משהו: אנשים הם קפסולות מפוספסות, רכבים וחפצים הם קוביות.
        כל שינוי כאן חינם ומיידי. כששומרים, תנועת המצלמה והמיקום שלה נכתבים בפרומפט של השוט.
      </div>
      <div className="bo-main">
        <div>
          <canvas ref={canvas} width={W} height={H} className="bo-canvas" style={{ aspectRatio: `${W} / ${H}` }} />
          <div className="row" style={{ marginTop: 6 }}>
            <button className="primary" onClick={() => setPlaying(!playing)}>{playing ? "⏸ עצור" : "▶ נגן"}</button>
            <button onClick={() => { clock.current.t = 0; if (all && shots[0]) setSel(shots[0].id); repaint(); }}>⏮ מההתחלה</button>
            <label className="row" style={{ gap: 4 }}>
              <input type="checkbox" checked={all} onChange={(e) => { setAll(e.target.checked); clock.current.t = e.target.checked ? startOf(sel) : 0; }} />
              כל הסרט ברצף (עם קאטים)
            </label>
            <label className="row" style={{ gap: 4 }} title="כך נראה סרטון המדריך שהמנוע מקבל: קרוב = בהיר, רחוק = כהה">
              <input type="checkbox" checked={depthView} onChange={(e) => { setDepthView(e.target.checked); repaint(); }} />
              תצוגת עומק
            </label>
          </div>
          <div className="bo-strip" role="list">
            {shots.map((s) => (
              <button key={s.id} role="listitem" className={`bo-seg ${s.id === sel ? "on" : ""}`} style={{ flexGrow: s.duration }} onClick={() => pick(s.id)}
                title={`${s.id}: ${s.action || ""}`}>
                {s.id}{drafts[s.id] ? " •" : s.saved ? " ✓" : ""}{s.guide ? " 🎞" : ""}
              </button>
            ))}
          </div>
          <div className="muted" style={{ fontSize: 12 }}>✓ = סקיצה שמורה · • = שינוי שעוד לא נשמר · 🎞 = יש סרטון מדריך</div>
          {progress && <div className="note">{progress}</div>}
          <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>
            {gstat?.ok
              ? "🎞 מנוע LTX יקבל את הסקיצה כסרטון מדריך (עומק) ויעתיק ממנה מצלמה ותזמון."
              : `ℹ️ המצלמה מהסקיצה נכתבת בפרומפט במילים. ${gstat?.why ? "סרטון מדריך לא זמין: " + gstat.why + "." : ""}`}
          </div>
        </div>
        {cur && scene && (
          <div className="panel bo-side">
            <div className="row">
              <b>{cur.id}</b>
              <span className="muted">{cur.duration} ש׳</span>
              {locked && <span title="נעול">🔒 נעול</span>}
            </div>
            <div style={{ margin: "4px 0 8px" }}>{cur.action}</div>
            <div className="field">
              <label>✏️ שינוי במילים</label>
              <div className="row">
                <input value={words} disabled={locked || busy} placeholder="למשל: מצלמה נמוכה יותר, איטית, מהצד" onChange={(e) => setWords(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && change()} style={{ flex: 1 }} />
                <button disabled={locked || busy || !words.trim()} onClick={change}>{busy ? "…" : "שנה"}</button>
              </div>
            </div>
            <div className="field">
              <label>תנועת מצלמה</label>
              <select value={scene.camera.move} disabled={locked} onChange={(e) => setCam("move", e.target.value)}>
                {MOVE.map((m) => <option key={m} value={m}>{MOVE_HE[m] || m}</option>)}
              </select>
            </div>
            <Slider label="גובה מצלמה" unit=" מ׳" min={0.1} max={20} step={0.1} value={scene.camera.height} disabled={locked} onChange={(v: number) => setCam("height", v)} />
            <Slider label="מרחק" unit=" מ׳" min={0.5} max={40} step={0.1} value={scene.camera.distance} disabled={locked} onChange={(v: number) => setCam("distance", v)} />
            <Slider label="עדשה" unit="mm" min={14} max={200} step={1} value={scene.camera.lens} disabled={locked} onChange={(v: number) => setCam("lens", v)} />
            <Slider label="צד (0 = מלפנים)" unit="°" min={-180} max={180} step={5} value={scene.camera.yaw} disabled={locked} onChange={(v: number) => setCam("yaw", v)} />
            <Slider label="גובה מבט" unit=" מ׳" min={0} max={6} step={0.1} value={scene.camera.aim_height} disabled={locked} onChange={(v: number) => setCam("aim_height", v)} />
            <Slider label="מהירות תנועה" unit="×" min={0.2} max={3} step={0.1} value={scene.camera.speed} disabled={locked} onChange={(v: number) => setCam("speed", v)} />
            <Slider label="הטיה (דאץ׳)" unit="°" min={-45} max={45} step={1} value={scene.camera.roll} disabled={locked} onChange={(v: number) => setCam("roll", v)} />
            <div className="field">
              <label>מבט מלמעלה (גרור עיגול כדי להזיז; עיגול ריק = לאן מגיע בסוף)</label>
              <TopView scene={scene} disabled={locked} onChange={setScene} />
            </div>
            {scene.objects.map((o: any, i: number) => (
              <div key={i} className="row bo-obj">
                <input type="color" value={o.color} disabled={locked} onChange={(e) => setObj(i, "color", e.target.value)} aria-label="צבע" />
                <select value={o.kind} disabled={locked} onChange={(e) => setObj(i, "kind", e.target.value)}>
                  {Object.keys(KIND_HE).map((k) => <option key={k} value={k}>{KIND_HE[k]}</option>)}
                </select>
                <input value={o.label} disabled={locked} placeholder="שם" onChange={(e) => setObj(i, "label", e.target.value)} style={{ flex: 1, minWidth: 60 }} />
                <button className="small" disabled={locked} title="הסר" onClick={() => setScene({ ...scene, objects: scene.objects.filter((_: any, j: number) => j !== i) })}>✕</button>
              </div>
            ))}
            <div className="row">
              <button className="small" disabled={locked || scene.objects.length >= 20} onClick={() => setScene({ ...scene, objects: [...scene.objects, { kind: "person", label: "", color: "#4a90d9", x: 2, z: 0, to_x: 2, to_z: 0, rot: 0 }] })}>+ אדם</button>
              <button className="small" disabled={locked || scene.objects.length >= 20} onClick={() => setScene({ ...scene, objects: [...scene.objects, { kind: "car", label: "", color: "#a7aab0", x: 0, z: 4, to_x: 0, to_z: 4, rot: 0 }] })}>+ רכב</button>
              <button className="small" disabled={locked || scene.objects.length >= 20} onClick={() => setScene({ ...scene, objects: [...scene.objects, { kind: "prop", label: "", color: "#a7aab0", x: -2, z: 2, to_x: -2, to_z: 2, rot: 0 }] })}>+ חפץ</button>
            </div>
            <div className="muted ltr" style={{ fontSize: 12, margin: "8px 0" }} title="כך המצלמה תתואר בפרומפט">📝 {cur.camera_words}</div>
            <div className="row">
              <button className="primary" disabled={locked || !dirty} onClick={save}>💾 שמור סקיצה</button>
              {dirty && <button onClick={() => { const d = { ...drafts }; delete d[cur.id]; setDrafts(d); }}>בטל שינויים</button>}
              {cur.saved && !dirty && <button disabled={locked} onClick={reset}>↺ חזרה למקור</button>}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
