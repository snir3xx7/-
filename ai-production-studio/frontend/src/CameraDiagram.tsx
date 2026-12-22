import React from "react";

// A drawn diagram of the shot spec (not a generated picture): where the camera stands, how high,
// which way it moves, and how much of the person the frame holds.

const DIST: Record<string, number> = {
  "Extreme wide shot": 92, "Wide shot": 80, "Medium wide shot": 66, "Medium shot": 54,
  "Medium close-up": 44, "Close-up": 36, "Extreme close-up": 28, "Insert": 26,
};
const FOV: Record<string, number> = {
  "Extreme wide shot": 34, "Wide shot": 28, "Medium wide shot": 22, "Medium shot": 18,
  "Medium close-up": 14, "Close-up": 11, "Extreme close-up": 8, "Insert": 8,
};
// visible part of a standing person (top/bottom as a fraction of body height, 0 = top of head)
const CROP: Record<string, [number, number]> = {
  "Extreme wide shot": [-1.6, 1.4], "Wide shot": [-0.1, 1.06], "Medium wide shot": [-0.08, 0.72],
  "Medium shot": [-0.06, 0.52], "Medium close-up": [-0.05, 0.36], "Close-up": [-0.03, 0.22],
  "Extreme close-up": [0.04, 0.13], "Insert": [0.5, 0.66],
};
const ARROW = "#f5b942";

function Arrow({ x1, y1, x2, y2 }: { x1: number; y1: number; x2: number; y2: number }) {
  const a = Math.atan2(y2 - y1, x2 - x1);
  const h = 6;
  const p1 = `${x2 - h * Math.cos(a - 0.5)},${y2 - h * Math.sin(a - 0.5)}`;
  const p2 = `${x2 - h * Math.cos(a + 0.5)},${y2 - h * Math.sin(a + 0.5)}`;
  return (
    <g stroke={ARROW} fill={ARROW} strokeWidth={2}>
      <line x1={x1} y1={y1} x2={x2} y2={y2} />
      <polygon points={`${x2},${y2} ${p1} ${p2}`} />
    </g>
  );
}

function Cam({ x, y, rot }: { x: number; y: number; rot: number }) {
  return (
    <g transform={`translate(${x},${y}) rotate(${rot})`}>
      <rect x={-9} y={-6} width={13} height={12} rx={2} fill="#5aa0ff" />
      <polygon points="4,-4 10,-7 10,7 4,4" fill="#5aa0ff" />
    </g>
  );
}

export default function CameraDiagram({ frame, angle, move, aspect = "16:9", small = false }:
  { frame?: string; angle?: string; move?: string; aspect?: string; small?: boolean }) {
  const f = frame && DIST[frame] ? frame : "Medium shot";
  const ang = angle || "Eye level";
  const mv = move || "Static";
  // --- panel 1: top view (x 0..120)
  const sx = 100, sy = 62, d = DIST[f], fov = FOV[f];
  const cx = sx - d, cy = sy;
  const top = (
    <g>
      <text x={60} y={12} textAnchor="middle" className="cd-t">מבט מלמעלה</text>
      <polygon points={`${cx + 8},${cy} ${sx + 10},${sy - fov} ${sx + 10},${sy + fov}`} fill="#5aa0ff22" stroke="#5aa0ff55" />
      <circle cx={sx} cy={sy} r={7} fill="#e8e8ee" />
      <circle cx={sx + 4} cy={sy} r={2} fill="#333" />
      {ang === "Over-the-shoulder" && <circle cx={cx + 14} cy={cy - 6} r={6} fill="#9a9aa8" />}
      <Cam x={cx} y={cy} rot={0} />
      {mv === "Slow dolly-in" && <Arrow x1={cx - 2} y1={cy + 16} x2={cx + 22} y2={cy + 16} />}
      {mv === "Dolly-out" && <Arrow x1={cx + 14} y1={cy + 16} x2={cx - 10} y2={cy + 16} />}
      {mv === "Tracking" && <Arrow x1={cx} y1={cy + 22} x2={cx} y2={cy - 22} />}
      {(mv === "Pan left" || mv === "Pan right") && (
        <path d={`M ${cx + 14} ${cy + (mv === "Pan left" ? 14 : -14)} Q ${cx + 22} ${cy} ${cx + 14} ${cy + (mv === "Pan left" ? -14 : 14)}`}
          stroke={ARROW} strokeWidth={2} fill="none" markerEnd="url(#cd-ah)" />
      )}
      {mv === "Orbit" && (
        <path d={`M ${sx - 22} ${sy + 18} A 26 26 0 0 0 ${sx + 20} ${sy + 20}`} stroke={ARROW} strokeWidth={2} fill="none" markerEnd="url(#cd-ah)" />
      )}
      {mv === "Handheld" && <polyline points={`${cx - 8},${cy + 18} ${cx - 3},${cy + 13} ${cx + 2},${cy + 18} ${cx + 7},${cy + 13} ${cx + 12},${cy + 18}`} stroke={ARROW} strokeWidth={2} fill="none" />}
    </g>
  );
  // --- panel 2: side view (x 120..240)
  const gx = 120, ground = 108, px = gx + 92;
  const camH: Record<string, number> = { "Low angle": 98, "Eye level": 62, "High angle": 36, "Top-down": 24, "Dutch angle": 62, "Over-the-shoulder": 62 };
  const ch = camH[ang] ?? 62;
  const camX = ang === "Top-down" ? px - 2 : gx + 32;
  const rot = ang === "Top-down" ? 90 : ang === "Dutch angle" ? -20 : (Math.atan2(62 - ch, px - camX) * 180) / Math.PI;
  const side = (
    <g>
      <text x={gx + 60} y={12} textAnchor="middle" className="cd-t">מבט מהצד</text>
      <line x1={gx + 6} y1={ground} x2={gx + 116} y2={ground} stroke="#555" />
      <circle cx={px} cy={52} r={7} fill="#e8e8ee" />
      <line x1={px} y1={59} x2={px} y2={88} stroke="#e8e8ee" strokeWidth={4} />
      <line x1={px} y1={88} x2={px - 6} y2={ground} stroke="#e8e8ee" strokeWidth={3} />
      <line x1={px} y1={88} x2={px + 6} y2={ground} stroke="#e8e8ee" strokeWidth={3} />
      {ang === "Over-the-shoulder" && <circle cx={camX + 18} cy={58} r={7} fill="#9a9aa8" />}
      {ang !== "Top-down" && <line x1={camX} y1={ch + 6} x2={camX} y2={ground} stroke="#777" strokeDasharray="2 2" />}
      <Cam x={camX} y={ch} rot={rot} />
      {mv === "Crane up" && <Arrow x1={camX - 12} y1={ch + 18} x2={camX - 12} y2={ch - 14} />}
      {(mv === "Tilt up" || mv === "Tilt down") && (
        <path d={`M ${camX + 14} ${ch + (mv === "Tilt up" ? 10 : -10)} Q ${camX + 22} ${ch} ${camX + 14} ${ch + (mv === "Tilt up" ? -10 : 10)}`}
          stroke={ARROW} strokeWidth={2} fill="none" markerEnd="url(#cd-ah)" />
      )}
    </g>
  );
  // --- panel 3: the frame itself — how much of a standing person it holds (x 240..360)
  const [ax, ay] = aspect.split(":").map(Number);
  const ratio = ax && ay ? ax / ay : 16 / 9;
  const bw = ratio >= 108 / 88 ? 108 : 88 * ratio;
  const bh = bw / ratio;
  const bx = 300 - bw / 2, by = 66 - bh / 2;
  const [c0, c1] = CROP[f];
  const H = 100; // person height in person units
  const sc = bh / ((c1 - c0) * H);
  const tx = bx + bw / 2, ty = by - c0 * H * sc;
  const fr = (
    <g>
      <text x={300} y={12} textAnchor="middle" className="cd-t">מה רואים בפריים</text>
      <svg x={bx} y={by} width={bw} height={bh} overflow="hidden">
        <rect x={0} y={0} width={bw} height={bh} fill="#22242c" />
        <g transform={`translate(${tx - bx},${ty - by}) scale(${sc})${ang === "Dutch angle" ? " rotate(12 0 50)" : ""}`} fill="#e8e8ee" stroke="#e8e8ee">
          <line x1={-60} y1={H} x2={60} y2={H} stroke="#555" strokeWidth={1.5 / sc} />
          <circle cx={0} cy={9} r={9} stroke="none" />
          <circle cx={-3.2} cy={8} r={1.3} fill="#333" stroke="none" />
          <circle cx={3.2} cy={8} r={1.3} fill="#333" stroke="none" />
          <rect x={-11} y={20} width={22} height={36} rx={6} stroke="none" />
          <line x1={-11} y1={24} x2={-17} y2={56} strokeWidth={5} />
          <line x1={11} y1={24} x2={17} y2={56} strokeWidth={5} />
          <circle cx={17} cy={58} r={3.2} stroke="none" />
          <line x1={-5} y1={56} x2={-6} y2={H} strokeWidth={6} />
          <line x1={5} y1={56} x2={6} y2={H} strokeWidth={6} />
        </g>
      </svg>
      <rect x={bx} y={by} width={bw} height={bh} fill="none" stroke="#5aa0ff" strokeWidth={2} />
    </g>
  );
  return (
    <figure className="cam-diagram" style={{ margin: 0 }} aria-label={`תרשים מצלמה: ${f}, ${ang}, ${mv}`}>
      <svg viewBox="0 0 360 120" width="100%" style={{ maxWidth: small ? 300 : 420, direction: "ltr", background: "#14151b", borderRadius: 6 }}>
        <defs>
          <marker id="cd-ah" markerWidth="6" markerHeight="6" refX="4" refY="3" orient="auto">
            <polygon points="0,0 6,3 0,6" fill={ARROW} />
          </marker>
        </defs>
        {top}
        <line x1={120} y1={18} x2={120} y2={114} stroke="#2a2b33" />
        {side}
        <line x1={240} y1={18} x2={240} y2={114} stroke="#2a2b33" />
        {fr}
      </svg>
      {!small && <figcaption className="muted" style={{ fontSize: 11 }}>תרשים לפי מפרט השוט (שרטוט, לא תמונה שנוצרה) · {f} · {ang} · {mv}</figcaption>}
    </figure>
  );
}
