import * as THREE from '../vendor/three.module.min.js';

// ── Procedural textures ─────────────────────────────────────────────────────
// ExtrudeGeometry gives the side faces UVs equal to the shape's x/y in mm, so a
// texture can be painted in millimetre space: the grip stipple lands exactly on
// the grip, wherever the CSG cuts went.
const MM = { x0: -135, x1: 85, y0: -135, y1: 25, px: 6 };   // painted window (mm) and pixels per mm

function mmTexture(paint, { normal = false, strength = 2.2 } = {}) {
  const W = Math.round((MM.x1 - MM.x0) * MM.px), H = Math.round((MM.y1 - MM.y0) * MM.px);
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  const g = c.getContext('2d');
  // mm → canvas (y up)
  g.setTransform(MM.px, 0, 0, -MM.px, -MM.x0 * MM.px, MM.y1 * MM.px);
  paint(g);
  let out = c;
  if (normal) {   // height (red channel) → tangent-space normal map
    const src = g.getImageData(0, 0, W, H).data, n = document.createElement('canvas'); n.width = W; n.height = H;
    const ng = n.getContext('2d'), img = ng.createImageData(W, H), d = img.data;
    const h = (x, y) => src[(Math.min(H - 1, Math.max(0, y)) * W + Math.min(W - 1, Math.max(0, x))) * 4] / 255;
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const dx = (h(x - 1, y) - h(x + 1, y)) * strength, dy = (h(x, y + 1) - h(x, y - 1)) * strength;
      const l = Math.hypot(dx, dy, 1), i = (y * W + x) * 4;
      d[i] = (dx / l * 0.5 + 0.5) * 255; d[i + 1] = (dy / l * 0.5 + 0.5) * 255; d[i + 2] = (1 / l * 0.5 + 0.5) * 255; d[i + 3] = 255;
    }
    ng.putImageData(img, 0, 0); out = n;
  }
  const t = new THREE.CanvasTexture(out);
  t.repeat.set(1 / (MM.x1 - MM.x0), 1 / (MM.y1 - MM.y0));
  t.offset.set(-MM.x0 / (MM.x1 - MM.x0), -MM.y0 / (MM.y1 - MM.y0));
  t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping; t.anisotropy = 8;
  return t;
}

const GRIP_PANEL = [[-44, -64], [-61, -112], [-117, -112], [-104, -72], [-97, -52], [-50, -52]];
function gripStipple(g, GRIP_PANEL) {
  g.fillStyle = 'rgb(128,128,128)'; g.fillRect(MM.x0, MM.y0, MM.x1 - MM.x0, MM.y1 - MM.y0);
  // fine polymer grain everywhere
  for (let i = 0; i < 26000; i++) { const v = 120 + Math.random() * 16; g.fillStyle = `rgb(${v},${v},${v})`; g.fillRect(MM.x0 + Math.random() * 220, MM.y0 + Math.random() * 160, 0.25, 0.25); }
  // stippled grip panel: dense raised cones
  g.save(); g.beginPath(); GRIP_PANEL.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y)); g.closePath(); g.clip();
  for (let y = -114; y < -48; y += 0.9) for (let x = -120; x < -40; x += 0.9) {
    const jx = x + (Math.random() - .5) * 0.6, jy = y + (Math.random() - .5) * 0.6, r = 0.38 + Math.random() * 0.18;
    const gr = g.createRadialGradient(jx, jy, 0, jx, jy, r); gr.addColorStop(0, 'rgb(230,230,230)'); gr.addColorStop(1, 'rgba(128,128,128,0)');
    g.fillStyle = gr; g.beginPath(); g.arc(jx, jy, r, 0, Math.PI * 2); g.fill();
  }
  g.restore();
  // engraved border around the panel
  g.strokeStyle = 'rgb(60,60,60)'; g.lineWidth = 0.5; g.beginPath(); GRIP_PANEL.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y)); g.closePath(); g.stroke();
}
function slideGrain(g) {    // fine horizontal machining marks for the slide's roughness
  g.fillStyle = 'rgb(105,105,105)'; g.fillRect(MM.x0, MM.y0, MM.x1 - MM.x0, MM.y1 - MM.y0);
  for (let i = 0; i < 2400; i++) { const v = 85 + Math.random() * 45; g.strokeStyle = `rgba(${v},${v},${v},.7)`; g.lineWidth = 0.08 + Math.random() * 0.12; const y = MM.y0 + Math.random() * 160, x = MM.x0 + Math.random() * 220; g.beginPath(); g.moveTo(x, y); g.lineTo(x + 6 + Math.random() * 40, y); g.stroke(); }
  // handling marks: oily fingerprints read glossier than the matte finish (darker = smoother)
  const print = (cx, cy, rot) => {
    g.save(); g.translate(cx, cy); g.rotate(rot); g.scale(1, 1.35);
    for (let r = 1.2; r < 7.5; r += 0.42 + Math.random() * 0.08) {
      g.strokeStyle = `rgba(55,55,55,${0.35 * (1 - r / 8)})`; g.lineWidth = 0.16;
      g.beginPath(); g.ellipse(0, 0, r, r * 0.92, 0, Math.random() * 0.6, Math.PI * 2 - Math.random() * 0.6); g.stroke();
    }
    g.restore();
  };
  print(-112, 6, 0.4); print(-96, 3, -0.3); print(-60, 10, 0.9); print(-20, 4, 0.2); print(30, 8, -0.7);
  // soft smudges + the slight polish where the hand racks the slide (rear serrations)
  for (let i = 0; i < 18; i++) {
    const x = MM.x0 + Math.random() * 220, y = MM.y0 + 80 + Math.random() * 80, r = 4 + Math.random() * 12, dark = Math.random() < 0.6;
    const gr = g.createRadialGradient(x, y, 0, x, y, r); gr.addColorStop(0, dark ? 'rgba(60,60,60,.28)' : 'rgba(160,160,160,.22)'); gr.addColorStop(1, 'rgba(105,105,105,0)');
    g.fillStyle = gr; g.fillRect(x - r, y - r, 2 * r, 2 * r);
  }
  const wear = g.createLinearGradient(-135, 0, -100, 0); wear.addColorStop(0, 'rgba(50,50,50,.45)'); wear.addColorStop(1, 'rgba(50,50,50,0)');
  g.fillStyle = wear; g.fillRect(-135, MM.y0, 35, 160);
}

export function createMaterials() {
  const std = (o) => new THREE.MeshStandardMaterial(o);
  const phys = (o) => new THREE.MeshPhysicalMaterial(o);
  const gripN = mmTexture(g => gripStipple(g, GRIP_PANEL), { normal: true, strength: 2.6 });
  const slideR = mmTexture(slideGrain); slideR.colorSpace = THREE.NoColorSpace;
  return {
    slide:   phys({ color: 0x3a3c41, metalness: 0.62, roughness: 0.42, roughnessMap: slideR, clearcoat: 0.18, clearcoatRoughness: 0.5 }),
    polymer: phys({ color: 0x2a2b2e, metalness: 0.0, roughness: 0.68, normalMap: gripN, normalScale: new THREE.Vector2(0.9, 0.9), sheen: 0.35, sheenRoughness: 0.7, sheenColor: new THREE.Color(0x3a3a3a) }),
    polymer2: std({ color: 0x232427, metalness: 0.0, roughness: 0.9 }),
    magPoly: phys({ color: 0x262729, metalness: 0.0, roughness: 0.6, sheen: 0.2, sheenColor: new THREE.Color(0x333333) }),
    alum:    std({ color: 0x2b2c2e, metalness: 0.55, roughness: 0.55 }),
    barrel:  phys({ color: 0x3e3f43, metalness: 0.9, roughness: 0.26, clearcoat: 0.3, clearcoatRoughness: 0.3 }),
    steel:   std({ color: 0x7d8087, metalness: 0.92, roughness: 0.32 }),
    dark:    std({ color: 0x141517, metalness: 0.7, roughness: 0.48 }),
    spring:  std({ color: 0xb9bcc2, metalness: 0.95, roughness: 0.25 }),
    brass:   phys({ color: 0xd9a748, metalness: 1.0, roughness: 0.22, clearcoat: 0.2 }),
    nickel:  std({ color: 0xc9c6bd, metalness: 1.0, roughness: 0.25 }),
    copper:  std({ color: 0xc27346, metalness: 1.0, roughness: 0.28 }),
    primer:  std({ color: 0xc2b8a0, metalness: 1.0, roughness: 0.32 }),
    orange:  std({ color: 0xe8651a, metalness: 0.0, roughness: 0.55 }),
    white:   std({ color: 0xf4f1e8, metalness: 0.0, roughness: 0.45, emissive: 0x222222 }),
    coyote:  std({ color: 0x7a6447, metalness: 0.0, roughness: 0.85 }),
    green:   std({ color: 0x48642a, metalness: 0.0, roughness: 0.6 }),
  };
}

// Stippled polymer frame for a grip panel of a given outline (mm, side view)
export function polymerFrame(panel, color = 0x2a2b2e) {
  const n = mmTexture(g => gripStipple(g, panel), { normal: true, strength: 2.6 });
  return new THREE.MeshPhysicalMaterial({ color, metalness: 0.0, roughness: 0.68, normalMap: n, normalScale: new THREE.Vector2(0.9, 0.9), sheen: 0.35, sheenRoughness: 0.7, sheenColor: new THREE.Color(0x3a3a3a) });
}
// Grip panels: walnut with diamond checkering, or black checkered plastic
export function gripPanelMaterial(kind) {
  const wood = kind === 'wood';
  const col = mmTexture(g => {
    g.fillStyle = wood ? '#5a2e17' : '#1c1c1e'; g.fillRect(MM.x0, MM.y0, MM.x1 - MM.x0, MM.y1 - MM.y0);
    if (wood) for (let i = 0; i < 900; i++) {   // grain: long wavy streaks
      const y = MM.y0 + Math.random() * 160, x = MM.x0 + Math.random() * 220, l = 20 + Math.random() * 60, v = Math.random();
      g.strokeStyle = v < .5 ? `rgba(30,12,4,${.15 + Math.random() * .3})` : `rgba(150,80,40,${.1 + Math.random() * .2})`;
      g.lineWidth = 0.15 + Math.random() * 0.5; g.beginPath(); g.moveTo(x, y);
      g.bezierCurveTo(x + l / 3, y + (Math.random() - .5) * 4, x + 2 * l / 3, y + (Math.random() - .5) * 4, x + l, y + (Math.random() - .5) * 3); g.stroke();
    }
  });
  col.colorSpace = THREE.SRGBColorSpace; col.rotation = 0;
  const nrm = mmTexture(g => {           // diamond checkering height field
    g.fillStyle = 'rgb(128,128,128)'; g.fillRect(MM.x0, MM.y0, MM.x1 - MM.x0, MM.y1 - MM.y0);
    g.strokeStyle = 'rgb(40,40,40)'; g.lineWidth = 0.35;
    for (let k = -400; k < 400; k += 1.6) { g.beginPath(); g.moveTo(k, MM.y0); g.lineTo(k + 160 * 0.6, MM.y1); g.stroke(); g.beginPath(); g.moveTo(k, MM.y1); g.lineTo(k + 160 * 0.6, MM.y0); g.stroke(); }
  }, { normal: true, strength: 3 });
  return new THREE.MeshPhysicalMaterial({ color: 0xffffff, map: col, normalMap: nrm, normalScale: new THREE.Vector2(0.8, 0.8), metalness: 0, roughness: wood ? 0.5 : 0.7, clearcoat: wood ? 0.45 : 0, clearcoatRoughness: 0.4 });
}

// A photo-studio environment: dim room + soft boxes and strip lights, so metal
// shows long crisp highlights instead of a flat grey reflection.
export function studioEnvironment(renderer) {
  const s = new THREE.Scene();
  const room = new THREE.Mesh(new THREE.BoxGeometry(20, 12, 20), new THREE.MeshBasicMaterial({ color: 0x6b6156, side: THREE.BackSide }));
  room.position.y = 4; s.add(room);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(20, 20), new THREE.MeshBasicMaterial({ color: 0x8a7a64 })); floor.rotation.x = -Math.PI / 2; floor.position.y = -1.9; s.add(floor);
  const panel = (w, h, power, pos, look, tint = 0xffffff) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(tint).multiplyScalar(power), side: THREE.DoubleSide }));
    m.position.set(...pos); m.lookAt(...look); s.add(m);
  };
  panel(7, 4, 3.6, [0, 9.5, 0], [0, 0, 0]);                 // overhead soft box
  panel(0.9, 8, 10, [-8, 3, 4], [0, 0, 0], 0xfff1dc);     // key strip (warm)
  panel(0.9, 8, 6, [8, 3, -3], [0, 0, 0], 0xdce8ff);      // rim strip (cool)
  panel(6, 2.2, 3, [0, 2, 9.5], [0, 0, 0]);               // front fill
  panel(6, 2.2, 1.6, [0, 2, -9.5], [0, 0, 0], 0xffe0b0);  // back fill
  const pm = new THREE.PMREMGenerator(renderer);
  const tex = pm.fromScene(s, 0.02).texture; pm.dispose();
  return tex;
}

// Colour coding by function, used in X-ray and in the parts list.
export const SYS = {
  fire:   { color: 0xff4a2a, he: 'מערכת ירי',        en: 'Fire control' },
  lock:   { color: 0xffb02e, he: 'נעילה ותנועה',      en: 'Locking / moving parts' },
  feed:   { color: 0x6ad06a, he: 'הזנה',              en: 'Feeding' },
  spring: { color: 0x5ab8ff, he: 'קפיצים',            en: 'Springs' },
  gas:    { color: 0xd46cff, he: 'מערכת גזים',        en: 'Gas system' },
  ammo:   { color: 0xffe27a, he: 'תחמושת',            en: 'Ammunition' },
  body:   { color: 0x8fd8ff, he: 'גוף ומעטפת',        en: 'Housing' },
};
