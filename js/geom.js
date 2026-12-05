import * as THREE from '../vendor/three.module.min.js';
import { Brush, Evaluator, SUBTRACTION, INTERSECTION, ADDITION } from '../vendor/three-bvh-csg.module.js';

// ── Constructive solid geometry (boolean modelling) ─────────────────────────
// csg(base, [['-', geom, [x,y,z], [rx,ry,rz]], ['&', …], ['+', …]])
const evaluator = new Evaluator();
evaluator.attributes = ['position', 'uv', 'normal'];
evaluator.useGroups = false;
const OPS = { '-': SUBTRACTION, '&': INTERSECTION, '+': ADDITION };
const clean = g => { g = g.index ? g.toNonIndexed() : g; for (const k of Object.keys(g.attributes)) if (!['position', 'uv', 'normal'].includes(k)) g.deleteAttribute(k); g.clearGroups(); return g; };
export function csg(base, ops) {
  let a = new Brush(clean(base)); a.updateMatrixWorld();
  for (const [op, g, p, r] of ops) {
    const b = new Brush(clean(g));
    if (p) b.position.set(...p); if (r) b.rotation.set(...r);
    b.updateMatrixWorld();
    a = evaluator.evaluate(a, b, OPS[op]);
  }
  const out = a.geometry; out.computeBoundingBox(); out.computeBoundingSphere();
  return out;
}
export const box = (x0, x1, y0, y1, z0, z1) => { const g = new THREE.BoxGeometry(x1 - x0, y1 - y0, z1 - z0); g.translate((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2); return g; };
// cylinder along an axis ('x' | 'y' | 'z') between a0..a1, centred at (c1, c2) on the other two axes
export function cyl(axis, a0, a1, r, c1 = 0, c2 = 0, seg = 32) {
  const g = new THREE.CylinderGeometry(r, r, a1 - a0, seg);
  if (axis === 'x') { g.rotateZ(-Math.PI / 2); g.translate((a0 + a1) / 2, c1, c2); }
  else if (axis === 'z') { g.rotateX(Math.PI / 2); g.translate(c1, c2, (a0 + a1) / 2); }
  else g.translate(c1, (a0 + a1) / 2, c2);
  return g;
}
// Shape from a tiny path language: ['m',x,y] ['l',x,y] ['q',cx,cy,x,y] ['c',c1x,c1y,c2x,c2y,x,y]
export function shape(cmds, holes = []) {
  const draw = (p, cs) => { for (const c of cs) { const [k, ...a] = c; if (k === 'm') p.moveTo(...a); else if (k === 'l') p.lineTo(...a); else if (k === 'q') p.quadraticCurveTo(...a); else if (k === 'c') p.bezierCurveTo(...a); } };
  const s = new THREE.Shape(); draw(s, cmds);
  for (const h of holes) { const p = new THREE.Path(); draw(p, h); s.holes.push(p); }
  return s;
}
// Extrude a cross-section drawn in (z, y) along +X from x0 to x1 (prism for intersections).
export function prismX(pts, x0, x1) {
  const s = new THREE.Shape(pts.map(([z, y]) => new THREE.Vector2(z, y)));
  const g = new THREE.ExtrudeGeometry(s, { depth: x1 - x0, bevelEnabled: false, curveSegments: 8 });
  g.rotateY(Math.PI / 2); g.translate(x0, 0, 0);
  return g;
}

// Side-profile extrusion: a polygon drawn in the X/Y plane (mm), extruded along Z
// symmetrically and beveled. This is how a modeller blocks a pistol: draw the
// silhouette, then give it thickness and soften the edges.
export function profile(points, depth, { bevel = 1, holes = [], curveSegs = 3, curveSegments = 6 } = {}) {
  let s;
  if (points instanceof THREE.Shape) s = points;
  else {
    s = new THREE.Shape(points.map(p => new THREE.Vector2(p[0], p[1])));
    for (const h of holes) s.holes.push(new THREE.Path(h.map(p => new THREE.Vector2(p[0], p[1]))));
  }
  const d = Math.max(0.01, depth - 2 * bevel);
  const g = new THREE.ExtrudeGeometry(s, {
    depth: d, bevelEnabled: bevel > 0, bevelThickness: bevel, bevelSize: bevel * 0.9,
    bevelSegments: curveSegs, curveSegments, steps: 1,
  });
  g.translate(0, 0, -d / 2);
  g.computeVertexNormals();
  return g;
}

// Rounded rectangle helper used by profiles.
export function roundRect(x0, y0, x1, y1, r = 2, n = 4) {
  const pts = [];
  const arc = (cx, cy, a0) => { for (let i = 0; i <= n; i++) { const a = a0 + (i / n) * Math.PI / 2; pts.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r]); } };
  arc(x1 - r, y0 + r, -Math.PI / 2); arc(x1 - r, y1 - r, 0); arc(x0 + r, y1 - r, Math.PI / 2); arc(x0 + r, y0 + r, Math.PI);
  return pts;
}

export function circlePts(cx, cy, r, n = 20) {
  const p = []; for (let i = 0; i < n; i++) { const a = -i / n * Math.PI * 2; p.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r]); } return p;
}

// A cylinder lying along +X starting at x=0.
export function rod(len, r, seg = 20, r2 = r) {
  const g = new THREE.CylinderGeometry(r2, r, len, seg, 1);
  g.rotateZ(-Math.PI / 2); g.translate(len / 2, 0, 0); return g;
}
// Tube (hollow cylinder) along +X.
export function tube(len, rOut, rIn, seg = 28) {
  const s = new THREE.Shape(); s.absarc(0, 0, rOut, 0, Math.PI * 2, false);
  const h = new THREE.Path(); h.absarc(0, 0, rIn, 0, Math.PI * 2, true); s.holes.push(h);
  const g = new THREE.ExtrudeGeometry(s, { depth: len, bevelEnabled: false, curveSegments: seg });
  g.rotateY(Math.PI / 2); return g;      // now along +X from 0..len
}
// Lathe along +X from a list of [x, r] pairs (bullets, cases, firing pins…).
export function lathe(pairs, seg = 28) {
  const g = new THREE.LatheGeometry(pairs.map(([x, r]) => new THREE.Vector2(Math.max(r, 0.001), x)), seg);
  g.rotateZ(-Math.PI / 2); return g;
}

// Helical coil spring along +X, built at length `len` (use setLen to compress/extend it,
// so the wire is only scaled by the working ratio, not by the absolute length).
export function springGeom(coils, radius, wire, len = 60) {
  const pts = []; const N = coils * 18;
  for (let i = 0; i <= N; i++) { const t = i / N, a = t * coils * Math.PI * 2; pts.push(new THREE.Vector3(t * len, Math.cos(a) * radius, Math.sin(a) * radius)); }
  const g = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), N, wire, 6, false);
  g.userData.len = len; return g;
}
export const setLen = (mesh, L) => { mesh.scale.x = Math.max(0.05, L) / mesh.geometry.userData.len; };

// Cartridge: brass case + jacketed bullet, base at x=0, pointing +X.
// Dimensions are passed in (CIP/SAAMI nominal values).
export function cartridge(c, mats) {
  const g = new THREE.Group();
  const cs = new THREE.Mesh(lathe(c.casePts), mats.brass); cs.name = 'case';
  const bl = new THREE.Mesh(lathe(c.bulletPts), mats.copper); bl.name = 'bullet'; bl.position.x = c.seat;
  const pr = new THREE.Mesh(rod(0.4, c.primer, 16), mats.primer); pr.position.x = -0.15;
  g.add(cs, bl, pr); g.userData.parts = { case: cs, bullet: bl };
  return g;
}

export const CART = {
  // 9×19 mm Parabellum: case 19.15, OAL 29.69, rim Ø 9.96, bullet Ø 9.01
  p9: {
    len: 29.7, caseLen: 19.15, seat: 10.6, primer: 2.2,
    casePts: [[0, 0], [0, 4.98], [0.9, 4.98], [1.1, 4.3], [1.9, 4.3], [2.3, 4.96], [19.15, 4.82], [19.15, 4.52], [3, 3.9], [3, 0]],
    bulletPts: [[0, 0], [0, 4.505], [8.5, 4.505], [11.5, 4.0], [14, 3.1], [16.2, 2.0], [17.3, 1.0], [17.6, 0]],
  },
  // .45 ACP (11.43×23): case 22.8, OAL 32.4, rim Ø 12.19, bullet Ø 11.48 (230 gr FMJ)
  acp45: {
    len: 32.4, caseLen: 22.8, seat: 15.9, primer: 2.6,
    casePts: [[0, 0], [0, 6.1], [1.2, 6.1], [1.4, 5.2], [2.4, 5.2], [2.9, 6.05], [22.8, 6.0], [22.8, 5.72], [3.5, 5.3], [3.5, 0]],
    bulletPts: [[0, 0], [0, 5.74], [9, 5.74], [12, 5.15], [14.5, 3.9], [16, 2.3], [16.5, 0]],
  },
  // .380 ACP (9×17): case 17.3, OAL 25.0, rim Ø 9.5, bullet Ø 9.02
  acp380: {
    len: 25.0, caseLen: 17.3, seat: 13.7, primer: 2.2,
    casePts: [[0, 0], [0, 4.75], [0.9, 4.75], [1.1, 4.1], [1.9, 4.1], [2.3, 4.75], [17.3, 4.7], [17.3, 4.45], [3, 3.9], [3, 0]],
    bulletPts: [[0, 0], [0, 4.51], [5.5, 4.51], [8, 3.9], [10, 2.6], [11.1, 1.2], [11.3, 0]],
  },
  // 5.56×45 mm NATO: case 44.7, OAL 57.4, bullet Ø 5.70
  r556: {
    len: 57.4, caseLen: 44.7, seat: 38.4, primer: 2.2,
    casePts: [[0, 0], [0, 4.7], [0.9, 4.7], [1.1, 4.0], [2.0, 4.0], [2.4, 4.7], [36.5, 4.5], [39.4, 3.2], [44.7, 3.15], [44.7, 2.85], [38, 2.9], [3, 3.9], [3, 0]],
    bulletPts: [[0, 0], [0, 2.85], [9, 2.85], [12, 2.6], [15, 2.0], [17.5, 1.2], [19, 0.4], [19.2, 0]],
  },
};

export const ease = {
  inOut: t => t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2,
  out: t => 1 - (1 - t) * (1 - t),
  in: t => t * t,
  out3: t => 1 - Math.pow(1 - t, 3),
};
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const seg = (t, a, b) => clamp((t - a) / (b - a));
export const lerp = (a, b, t) => a + (b - a) * t;
