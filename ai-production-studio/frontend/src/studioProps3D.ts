// Builders for the virtual studio's equipment (used by StudioRoom3D.tsx). Everything here is drawn in code:
// a mixing console, studio monitors, outboard racks, a drum kit, guitars, a synth, a microphone, acoustic foam,
// fabric and hexagon panels, track lights and Edison bulbs. Units are metres; a builder returns a group that
// stands on y = 0 and faces +z unless it says otherwise. Nothing is loaded from the internet.
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

export function mat(color: string, rough = 0.7, metal = 0.0, extra: Partial<THREE.MeshStandardMaterialParameters> = {}) {
  return new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal, ...extra });
}
export function mesh(g: THREE.BufferGeometry, m: THREE.Material | THREE.Material[], shadow = true) {
  const o = new THREE.Mesh(g, m);
  o.castShadow = shadow;
  o.receiveShadow = true;
  return o;
}
export const box = (w: number, h: number, d: number, m: THREE.Material | THREE.Material[]) => mesh(new THREE.BoxGeometry(w, h, d), m);
export const rbox = (w: number, h: number, d: number, m: THREE.Material, r = 0.02) =>
  mesh(new RoundedBoxGeometry(w, h, d, 3, Math.min(r, w / 2.01, h / 2.01, d / 2.01)), m);
export const cyl = (rt: number, rb: number, h: number, m: THREE.Material | THREE.Material[], seg = 24) =>
  mesh(new THREE.CylinderGeometry(rt, rb, h, seg), m);
const at = <T extends THREE.Object3D>(o: T, x: number, y: number, z: number): T => { o.position.set(x, y, z); return o; };

export const M = {
  black: mat("#141518", 0.55, 0.2),
  satin: mat("#1d1f24", 0.4, 0.5),
  chrome: mat("#d8dbe0", 0.18, 1.0),
  brass: mat("#b8913f", 0.3, 1.0),
  gold: mat("#caa04a", 0.28, 1.0),
  walnut: mat("#5b3a22", 0.45, 0.0),
  rubber: mat("#0e0e10", 0.85, 0.0),
  white: mat("#ececea", 0.35, 0.0),
};

function canvasTex(w: number, h: number, draw: (c: CanvasRenderingContext2D) => void, srgb = true) {
  const cv = document.createElement("canvas");
  cv.width = w;
  cv.height = h;
  draw(cv.getContext("2d")!);
  const t = new THREE.CanvasTexture(cv);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

// ------------------------------------------------------------------ surfaces
// acoustic wedge foam: tiles of ridges that alternate direction (colour + bump from the same drawing)
export function foamMaterial(color: string, rx: number, ry: number) {
  const draw = (c: CanvasRenderingContext2D) => {
    for (let ty = 0; ty < 4; ty++) for (let tx = 0; tx < 4; tx++) {
      const vert = (tx + ty) % 2 === 0;
      for (let k = 0; k < 6; k++) {
        const g = vert ? c.createLinearGradient(tx * 64 + k * 10.67, 0, tx * 64 + (k + 1) * 10.67, 0)
          : c.createLinearGradient(0, ty * 64 + k * 10.67, 0, ty * 64 + (k + 1) * 10.67);
        g.addColorStop(0, "#1a1a1a");
        g.addColorStop(0.55, "#d8d8d8");
        g.addColorStop(1, "#2a2a2a");
        c.fillStyle = g;
        if (vert) c.fillRect(tx * 64 + k * 10.67, ty * 64, 10.67, 64);
        else c.fillRect(tx * 64, ty * 64 + k * 10.67, 64, 10.67);
      }
    }
  };
  const bump = canvasTex(256, 256, draw, false);
  bump.wrapS = bump.wrapT = THREE.RepeatWrapping;
  bump.repeat.set(rx, ry);
  const shade = canvasTex(256, 256, (c) => { draw(c); c.globalCompositeOperation = "multiply"; c.fillStyle = "#9a9a9a"; c.fillRect(0, 0, 256, 256); c.globalCompositeOperation = "lighter"; c.fillStyle = "#303030"; c.fillRect(0, 0, 256, 256); });
  shade.wrapS = shade.wrapT = THREE.RepeatWrapping;
  shade.repeat.set(rx, ry);
  return new THREE.MeshStandardMaterial({ color, map: shade, bumpMap: bump, bumpScale: 6, roughness: 1 });
}

// soft plaster for the walls and the wall caps
export function plasterMaterial(color: string, rx = 1, ry = 1) {
  const t = canvasTex(512, 512, (c) => {
    c.fillStyle = "#f0ece4";
    c.fillRect(0, 0, 512, 512);
    for (let i = 0; i < 9000; i++) {
      const v = 225 + Math.random() * 30;
      c.fillStyle = `rgba(${v},${v - 4},${v - 10},${0.05 + Math.random() * 0.08})`;
      const r = 1 + Math.random() * 6;
      c.fillRect(Math.random() * 512, Math.random() * 512, r, r);
    }
  });
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(rx, ry);
  return new THREE.MeshStandardMaterial({ color, map: t, roughness: 0.92 });
}

// a woven fabric for panels, rugs and the amp grille
export function fabricMaterial(color: string, rx = 1, ry = 1, rough = 1) {
  const t = canvasTex(128, 128, (c) => {
    c.fillStyle = "#d0d0d0";
    c.fillRect(0, 0, 128, 128);
    for (let y = 0; y < 128; y += 2) for (let x = 0; x < 128; x += 2) {
      const v = 180 + ((x + y) % 4 ? 30 : 0) + Math.random() * 40;
      c.fillStyle = `rgb(${v},${v},${v})`;
      c.fillRect(x, y, 2, 2);
    }
  });
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(rx, ry);
  return new THREE.MeshStandardMaterial({ color, map: t, roughness: rough });
}

export function rug(w: number, d: number, color: string, border = "#2a2a2e") {
  const t = canvasTex(512, 512, (c) => {
    c.fillStyle = border;
    c.fillRect(0, 0, 512, 512);
    c.fillStyle = "#9a9a9a";
    c.fillRect(18, 18, 476, 476);
    for (let i = 0; i < 26000; i++) {
      const v = 110 + Math.random() * 90;
      c.fillStyle = `rgba(${v},${v},${v},.35)`;
      c.fillRect(18 + Math.random() * 476, 18 + Math.random() * 476, 2, 2);
    }
  });
  const m = new THREE.MeshStandardMaterial({ color, map: t, roughness: 1 });
  const o = mesh(new RoundedBoxGeometry(w, 0.014, d, 2, 0.006), m, false);
  o.position.y = 0.007;
  return o;
}

// ------------------------------------------------------------------ wall pieces
export function fabricPanel(w: number, h: number, color: string) {
  const g = new THREE.Group();
  g.add(at(rbox(w, h, 0.07, fabricMaterial(color, w * 3, h * 3), 0.025), 0, 0, 0.035));
  return g; // stands on its back (z = 0 is the wall); centre at (0,0)
}
export function hexPanel(r: number, color: string) {
  const o = mesh(new THREE.CylinderGeometry(r, r, 0.06, 6), fabricMaterial(color, 2, 2));
  o.rotation.x = Math.PI / 2;
  o.position.z = 0.03;
  const g = new THREE.Group();
  g.add(o);
  return g;
}

export function glassWall(len: number, h: number) {
  // along +x from 0 to len; the glass faces z
  const g = new THREE.Group();
  const glass = new THREE.MeshPhysicalMaterial({ color: "#cfe6ee", roughness: 0.04, metalness: 0, transparent: true, opacity: 0.14,
    envMapIntensity: 1.6, depthWrite: false, side: THREE.DoubleSide, clearcoat: 1 });
  const pane = new THREE.Mesh(new THREE.PlaneGeometry(len, h - 0.12), glass);
  pane.position.set(len / 2, h / 2 + 0.02, 0);
  pane.renderOrder = 3;
  g.add(pane);
  const fm = mat("#1a1b1e", 0.35, 0.8);
  g.add(at(box(len, 0.06, 0.07, fm), len / 2, 0.03, 0), at(box(len, 0.06, 0.07, fm), len / 2, h - 0.03, 0));
  const n = Math.max(1, Math.round(len / 1.25));
  for (let i = 0; i <= n; i++) g.add(at(box(0.05, h, 0.07, fm), (len * i) / n, h / 2, 0));
  return g;
}

// vertical walnut slats on a dark backing, from x0 to x1 on the wall z = 0
export function slatWall(x0: number, x1: number, h: number, woodMat: THREE.Material) {
  const g = new THREE.Group();
  g.add(at(box(x1 - x0, h, 0.02, mat("#120d0a", 0.9)), (x0 + x1) / 2, h / 2, 0.01));
  const n = Math.floor((x1 - x0) / 0.095);
  const im = new THREE.InstancedMesh(new THREE.BoxGeometry(0.05, h - 0.02, 0.035), woodMat, n);
  const m4 = new THREE.Matrix4();
  for (let i = 0; i < n; i++) im.setMatrixAt(i, m4.makeTranslation(x0 + 0.05 + i * 0.095, h / 2, 0.04));
  im.castShadow = im.receiveShadow = true;
  g.add(im);
  return g;
}

// ------------------------------------------------------------------ lights
// a track light on the top of a wall, aimed down at a point (a warm pool of light on the wall)
export function trackLight(scene: THREE.Scene, pos: THREE.Vector3, aim: THREE.Vector3, intensity = 45, color = "#ffd2a0") {
  const g = new THREE.Group();
  g.position.copy(pos);
  const head = new THREE.Group();
  head.add(at(cyl(0.045, 0.05, 0.16, M.black, 20), 0, -0.08, 0));
  const lens = mesh(new THREE.CircleGeometry(0.04, 20), new THREE.MeshStandardMaterial({ color: "#fff3df", emissive: "#ffd9a6", emissiveIntensity: 4 }), false);
  lens.rotation.x = Math.PI / 2;
  lens.position.y = -0.161;
  head.add(lens);
  g.add(at(cyl(0.012, 0.012, 0.1, M.black, 8), 0, 0.05, 0));
  g.add(head);
  scene.add(g);
  head.lookAt(aim);
  head.rotateX(-Math.PI / 2);
  const l = new THREE.SpotLight(color, intensity, 9, 0.6, 0.8, 2);
  l.position.copy(pos).add(new THREE.Vector3(0, -0.12, 0));
  l.target.position.copy(aim);
  scene.add(l, l.target);
  return l;
}

// an Edison bulb on a cord, with its own warm light
export function edisonBulb(scene: THREE.Scene, x: number, z: number, top: number, drop: number, glow = 1.6) {
  const g = new THREE.Group();
  g.add(at(cyl(0.007, 0.007, drop, M.black, 6), 0, top - drop / 2, 0));
  g.add(at(cyl(0.05, 0.03, 0.03, M.black, 16), 0, top - 0.015, 0));
  g.add(at(cyl(0.018, 0.022, 0.06, M.brass, 16), 0, top - drop - 0.03, 0));
  const bulbM = new THREE.MeshStandardMaterial({ color: "#ffd9a3", emissive: "#ffa64d", emissiveIntensity: 6, roughness: 0.2 });
  const b = mesh(new THREE.SphereGeometry(0.05, 20, 14), bulbM, false);
  b.scale.y = 1.3;
  b.position.y = top - drop - 0.11;
  g.add(b);
  g.position.set(x, 0, z);
  scene.add(g);
  const l = new THREE.PointLight("#ffae5e", glow, 4.5, 1.7);
  l.position.set(x, top - drop - 0.12, z);
  scene.add(l);
  return l;
}

// ------------------------------------------------------------------ gear
// a studio monitor speaker (white cone) on a stand; faces +z
export function studioMonitor(withStand = true) {
  const g = new THREE.Group();
  const y = withStand ? 1.05 : 0.24;
  g.add(at(rbox(0.3, 0.48, 0.32, M.black, 0.025), 0, y, 0));
  const cone = mesh(new THREE.CylinderGeometry(0.105, 0.06, 0.03, 32), mat("#e9e9e6", 0.5), false);
  cone.rotation.x = Math.PI / 2;
  g.add(at(cone, 0, y - 0.07, 0.165));
  const ring = mesh(new THREE.TorusGeometry(0.115, 0.008, 8, 32), M.satin, false);
  g.add(at(ring, 0, y - 0.07, 0.165));
  g.add(at(mesh(new THREE.SphereGeometry(0.03, 16, 10, 0, Math.PI * 2, 0, Math.PI / 2), mat("#d9d9d6", 0.3), false), 0, y + 0.13, 0.16));
  g.children[g.children.length - 1].rotation.x = Math.PI / 2;
  g.add(at(mesh(new THREE.CircleGeometry(0.008, 10), new THREE.MeshStandardMaterial({ color: "#fff", emissive: "#4af", emissiveIntensity: 3 }), false), 0.1, y - 0.2, 0.161));
  if (withStand) {
    g.add(at(cyl(0.035, 0.035, 0.8, M.satin, 12), 0, 0.41, 0));
    g.add(at(box(0.3, 0.02, 0.3, M.satin), 0, 0.81, 0));
    g.add(at(cyl(0.18, 0.2, 0.025, M.satin, 24), 0, 0.012, 0));
  }
  return g;
}

// the big mixing console: channel strips, knobs, faders, a meter bridge; faces +z (the engineer sits at +z)
export function mixingConsole(channels = 32) {
  const g = new THREE.Group();
  const W = 3.4;
  g.add(at(rbox(W, 0.7, 0.8, mat("#18191d", 0.5, 0.3), 0.02), 0, 0.35, -0.08));
  for (const s of [-1, 1]) g.add(at(rbox(0.08, 1.0, 1.15, M.walnut, 0.02), s * (W / 2 + 0.03), 0.5, -0.02));
  g.add(at(rbox(W, 0.05, 0.16, M.walnut, 0.02), 0, 0.73, 0.5)); // arm rest
  // the deck: channel strips drawn on a canvas, then knobs and faders on top
  const deck = new THREE.Group();
  deck.position.set(0, 0.76, 0.0);
  deck.rotation.x = 0.2;
  g.add(deck);
  const cw = 2048, ch = 640;
  const strip = (c: CanvasRenderingContext2D, glow: boolean) => {
    c.fillStyle = glow ? "#000" : "#2a2d33";
    c.fillRect(0, 0, cw, ch);
    const sw = cw / channels;
    const cols = ["#d9534f", "#f0c419", "#25d0a5", "#4a90d9", "#9b59b6", "#e8833a"];
    for (let i = 0; i < channels; i++) {
      const x = i * sw;
      if (!glow) {
        c.fillStyle = i % 2 ? "#30333a" : "#2b2e35";
        c.fillRect(x, 0, sw, ch);
        c.fillStyle = "#1c1e22";
        c.fillRect(x + sw * 0.47, ch * 0.62, sw * 0.06, ch * 0.33); // fader slot
        c.fillStyle = "#555a63";
        for (let k = 0; k < 10; k++) c.fillRect(x + sw * 0.25, ch * 0.63 + k * ch * 0.033, sw * 0.12, 1.5);
      }
      c.fillStyle = cols[Math.floor(i / 4) % cols.length];
      c.globalAlpha = glow ? 0.9 : 1;
      c.fillRect(x + 4, ch * 0.555, sw - 8, ch * 0.03); // scribble strip
      c.globalAlpha = 1;
      if (glow || true) { // little LEDs
        c.fillStyle = i % 3 ? "#25d07a" : "#ffb020";
        c.fillRect(x + sw * 0.7, ch * 0.5, 6, 6);
      }
    }
    // centre: a touch screen
    c.fillStyle = glow ? "#2a6fd6" : "#0b2a5a";
    c.fillRect(cw * 0.44, ch * 0.12, cw * 0.12, ch * 0.3);
    if (glow) {
      c.fillStyle = "#9cd2ff";
      for (let k = 0; k < 8; k++) c.fillRect(cw * 0.45, ch * 0.15 + k * 20, 60 + ((k * 37) % 120), 8);
    }
  };
  const map = canvasTex(cw, ch, (c) => strip(c, false));
  const emap = canvasTex(cw, ch, (c) => strip(c, true));
  const surf = new THREE.MeshStandardMaterial({ map, emissiveMap: emap, emissive: "#ffffff", emissiveIntensity: 0.9, roughness: 0.45, metalness: 0.3 });
  const top = mesh(new THREE.PlaneGeometry(W - 0.08, 1.0), surf, false);
  top.rotation.x = -Math.PI / 2;
  top.position.y = 0.031;
  deck.add(at(box(W - 0.06, 0.06, 1.02, mat("#202227", 0.5, 0.3)), 0, 0, 0), top);
  // knobs (one draw call)
  const rows = 7;
  const knobs = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.011, 0.013, 0.02, 12), mat("#cfd2d8", 0.35, 0.6), channels * rows);
  const m4 = new THREE.Matrix4();
  const kc = ["#d9534f", "#4a90d9", "#25d0a5", "#f0c419", "#cfd2d8", "#cfd2d8", "#9b59b6"];
  const sw = (W - 0.08) / channels;
  for (let i = 0; i < channels; i++) for (let r = 0; r < rows; r++) {
    const id = i * rows + r;
    knobs.setMatrixAt(id, m4.makeTranslation(-(W - 0.08) / 2 + sw * (i + 0.5), 0.04, -0.46 + r * 0.06));
    knobs.setColorAt(id, new THREE.Color(kc[r]));
  }
  knobs.castShadow = true;
  deck.add(knobs);
  const faders: THREE.Mesh[] = [];
  const fm = mat("#e2e4e8", 0.3, 0.4);
  const fr = mat("#d9534f", 0.35, 0.2);
  for (let i = 0; i < channels; i++) {
    const f = rbox(0.03, 0.022, 0.045, i >= channels - 2 ? fr : fm, 0.006);
    f.position.set(-(W - 0.08) / 2 + sw * (i + 0.5), 0.045, 0.2 + ((i * 7) % 5) * 0.03);
    f.userData.z0 = f.position.z;
    deck.add(f);
    faders.push(f);
  }
  // meter bridge with LED meters (redrawn while the studio is busy)
  const mc = document.createElement("canvas");
  mc.width = 1024;
  mc.height = 96;
  const mctx = mc.getContext("2d")!;
  const meterT = new THREE.CanvasTexture(mc);
  meterT.colorSpace = THREE.SRGBColorSpace;
  const drawMeters = (t: number, live: boolean) => {
    mctx.fillStyle = "#07080a";
    mctx.fillRect(0, 0, 1024, 96);
    const w = 1024 / channels;
    for (let i = 0; i < channels; i++) {
      const v = live ? 0.25 + 0.7 * Math.abs(Math.sin(t * 3.1 + i * 0.7) * Math.sin(t * 1.3 + i)) : 0.06;
      const n = Math.round(v * 12);
      for (let k = 0; k < 12; k++) {
        mctx.fillStyle = k >= n ? "#15181c" : k > 10 ? "#ff3b30" : k > 8 ? "#ffcc00" : "#2bd66b";
        mctx.fillRect(i * w + w * 0.25, 86 - k * 7, w * 0.5, 5);
      }
    }
    meterT.needsUpdate = true;
  };
  drawMeters(0, false);
  const bridge = new THREE.Group();
  bridge.position.set(0, 0.92, -0.5);
  bridge.rotation.x = -0.25;
  bridge.add(rbox(W - 0.1, 0.2, 0.12, mat("#1a1b1f", 0.45, 0.4), 0.015));
  const face = mesh(new THREE.PlaneGeometry(W - 0.3, 0.15), new THREE.MeshBasicMaterial({ map: meterT, toneMapped: false }), false);
  face.position.z = 0.061;
  bridge.add(face);
  g.add(bridge);
  // keyboard and mouse on the arm rest shelf
  g.add(at(rbox(0.46, 0.022, 0.15, M.black, 0.006), -0.15, 0.77, 0.38));
  g.add(at(rbox(0.06, 0.02, 0.1, M.black, 0.01), 0.22, 0.77, 0.4));
  return { group: g, faders, drawMeters, screenY: 1.02, screenZ: -0.55 };
}

// an outboard rack: gear faces drawn on a canvas (knobs, VU meters, LEDs that glow), warm light underneath
export function gearRack(units = 6, w = 0.56, d = 0.62, glow = "#ff8a2a") {
  const g = new THREE.Group();
  const h = units * 0.13 + 0.1;
  const legs = 0.08;
  g.add(at(rbox(w, h, d, mat("#16171a", 0.45, 0.5), 0.015), 0, legs + h / 2, 0));
  const fw = 256, fh = Math.round(256 * (h - 0.06) / (w - 0.04));
  const draw = (c: CanvasRenderingContext2D, lit: boolean) => {
    c.fillStyle = lit ? "#000" : "#1b1c20";
    c.fillRect(0, 0, fw, fh);
    const uh = fh / units;
    for (let u = 0; u < units; u++) {
      const y = u * uh;
      if (!lit) {
        const gr = c.createLinearGradient(0, y, 0, y + uh);
        const base = ["#2a2c31", "#3a3427", "#23262c", "#30343a"][u % 4];
        gr.addColorStop(0, base);
        gr.addColorStop(1, "#141518");
        c.fillStyle = gr;
        c.fillRect(4, y + 3, fw - 8, uh - 6);
        c.fillStyle = "#777";
        for (const sx of [10, fw - 14]) { c.beginPath(); c.arc(sx, y + uh / 2, 3, 0, 7); c.fill(); }
        for (let k = 0; k < 5; k++) {
          c.fillStyle = "#0c0c0d";
          c.beginPath();
          c.arc(60 + k * 30, y + uh / 2, uh * 0.2, 0, 7);
          c.fill();
          c.fillStyle = "#c9ccd2";
          c.fillRect(60 + k * 30 - 1, y + uh / 2 - uh * 0.2, 2, uh * 0.14);
        }
      }
      if (u % 2 === 0) { // VU meter with a warm backlight
        c.fillStyle = lit ? "#ffb35c" : "#e9d9b0";
        c.fillRect(fw - 78, y + uh * 0.2, 54, uh * 0.6);
        c.strokeStyle = "#222";
        c.lineWidth = 2;
        c.beginPath();
        c.moveTo(fw - 51, y + uh * 0.78);
        c.lineTo(fw - 40, y + uh * 0.32);
        c.stroke();
      }
      c.fillStyle = u % 3 ? "#2bd66b" : "#ff3b30";
      c.beginPath();
      c.arc(30, y + uh / 2, 3.2, 0, 7);
      c.fill();
    }
  };
  const map = canvasTex(fw, fh, (c) => draw(c, false));
  const emap = canvasTex(fw, fh, (c) => draw(c, true));
  const fm = new THREE.MeshStandardMaterial({ map, emissiveMap: emap, emissive: "#ffffff", emissiveIntensity: 1.2, roughness: 0.4, metalness: 0.5 });
  const face = mesh(new THREE.PlaneGeometry(w - 0.04, h - 0.06), fm, false);
  face.position.set(0, legs + h / 2, d / 2 + 0.002);
  g.add(face);
  // under-glow: a strip that lights the floor
  const strip = mesh(new THREE.BoxGeometry(w - 0.02, 0.012, 0.012), new THREE.MeshStandardMaterial({ color: "#000", emissive: glow, emissiveIntensity: 5 }), false);
  strip.position.set(0, legs - 0.01, d / 2 - 0.02);
  g.add(strip);
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) g.add(at(cyl(0.015, 0.015, legs, M.satin, 8), sx * (w / 2 - 0.04), legs / 2, sz * (d / 2 - 0.04)));
  const l = new THREE.PointLight(glow, 0.9, 1.4, 1.8);
  l.position.set(0, 0.03, d / 2 + 0.05);
  g.add(l);
  return g;
}

// an office chair; faces +z
export function officeChair(color = "#202226") {
  const g = new THREE.Group();
  const cm = fabricMaterial(color, 3, 3, 0.95);
  for (let i = 0; i < 5; i++) {
    const a = (i / 5) * Math.PI * 2;
    const leg = box(0.3, 0.03, 0.04, M.satin);
    leg.position.set(Math.cos(a) * 0.15, 0.07, Math.sin(a) * 0.15);
    leg.rotation.y = -a;
    g.add(leg);
    g.add(at(mesh(new THREE.SphereGeometry(0.025, 10, 8), M.black), Math.cos(a) * 0.29, 0.025, Math.sin(a) * 0.29));
  }
  g.add(at(cyl(0.025, 0.03, 0.35, M.chrome, 12), 0, 0.25, 0));
  g.add(at(rbox(0.5, 0.08, 0.48, cm, 0.035), 0, 0.46, 0));
  const back = rbox(0.46, 0.55, 0.06, cm, 0.03);
  back.position.set(0, 0.8, -0.24);
  back.rotation.x = -0.12;
  g.add(back);
  for (const s of [-1, 1]) {
    g.add(at(box(0.04, 0.2, 0.04, M.satin), s * 0.26, 0.56, -0.02));
    g.add(at(rbox(0.06, 0.03, 0.26, M.black, 0.012), s * 0.26, 0.66, 0.0));
  }
  return g;
}

// an electric guitar on a stand; the front of the body faces +z
export function guitar(finish: "sunburst" | "red" | "black" = "sunburst") {
  const s = new THREE.Shape();
  s.moveTo(0, -0.24);
  s.bezierCurveTo(0.21, -0.24, 0.2, -0.02, 0.11, 0.0);
  s.bezierCurveTo(0.08, 0.03, 0.16, 0.12, 0.1, 0.2);
  s.bezierCurveTo(0.06, 0.25, 0.03, 0.15, 0.0, 0.15);
  s.bezierCurveTo(-0.03, 0.15, -0.05, 0.22, -0.09, 0.17);
  s.bezierCurveTo(-0.14, 0.11, -0.08, 0.03, -0.11, 0.0);
  s.bezierCurveTo(-0.2, -0.02, -0.21, -0.24, 0, -0.24);
  const geo = new THREE.ExtrudeGeometry(s, { depth: 0.04, bevelEnabled: true, bevelThickness: 0.006, bevelSize: 0.006, bevelSegments: 3, curveSegments: 28 });
  geo.translate(0, 0, -0.02);
  const tex = canvasTex(256, 256, (c) => {
    if (finish === "sunburst") {
      const gr = c.createRadialGradient(128, 140, 10, 128, 128, 140);
      gr.addColorStop(0, "#f2b23a");
      gr.addColorStop(0.55, "#b5541a");
      gr.addColorStop(0.85, "#3a1608");
      gr.addColorStop(1, "#160703");
      c.fillStyle = gr;
    } else c.fillStyle = finish === "red" ? "#a3121a" : "#101012";
    c.fillRect(0, 0, 256, 256);
  });
  tex.repeat.set(2.27, 2.08);
  tex.offset.set(0.5, 0.5);
  const body = mesh(geo, new THREE.MeshPhysicalMaterial({ map: tex, roughness: 0.25, clearcoat: 1, clearcoatRoughness: 0.08 }));
  const g = new THREE.Group();
  g.add(body);
  const guard = mesh(new THREE.ShapeGeometry(s, 20), mat(finish === "black" ? "#efefe8" : "#f3efe2", 0.4), false);
  guard.scale.set(0.62, 0.55, 1);
  guard.position.set(-0.01, 0.0, 0.027);
  g.add(guard);
  for (let i = 0; i < 3; i++) g.add(at(box(0.075, 0.018, 0.008, mat("#eee", 0.4)), 0, 0.07 - i * 0.07, 0.032));
  g.add(at(box(0.06, 0.02, 0.01, M.chrome), 0, -0.15, 0.03));
  for (let i = 0; i < 3; i++) g.add(at(cyl(0.012, 0.012, 0.012, mat("#eee", 0.4), 12), 0.1, -0.1 - i * 0.04, 0.03).rotateX(Math.PI / 2));
  const neck = box(0.045, 0.5, 0.022, mat("#d8b57e", 0.5));
  g.add(at(neck, 0, 0.4, 0.012));
  g.add(at(box(0.043, 0.48, 0.006, mat("#3a2414", 0.6)), 0, 0.41, 0.026));
  g.add(at(box(0.075, 0.17, 0.016, finish === "black" ? mat("#101012", 0.3) : mat("#d8b57e", 0.5)), 0, 0.73, 0.012));
  for (let i = 0; i < 6; i++) g.add(at(cyl(0.006, 0.006, 0.02, M.chrome, 8), 0.045, 0.67 + i * 0.022, 0.012).rotateZ(Math.PI / 2));
  for (let i = 0; i < 6; i++) g.add(at(box(0.0015, 0.85, 0.0015, M.chrome), -0.016 + i * 0.0064, 0.26, 0.036));
  g.rotation.x = -0.18;
  g.position.y = 0.27;
  return g;
}
export function guitarStand(items: THREE.Object3D[]) {
  const g = new THREE.Group();
  const leg = (x: number) => {
    const l = cyl(0.01, 0.01, 0.5, M.black, 8);
    l.position.set(x, 0.22, -0.05);
    l.rotation.x = 0.35;
    g.add(l);
  };
  items.forEach((it, i) => {
    const x = (i - (items.length - 1) / 2) * 0.26;
    it.position.x = x;
    g.add(it);
    leg(x - 0.09);
    leg(x + 0.09);
    g.add(at(box(0.22, 0.02, 0.06, M.black), x, 0.05, 0.05));
  });
  return g;
}

export function amp() {
  const g = new THREE.Group();
  const tolex = mat("#141416", 0.85);
  g.add(at(rbox(0.56, 0.46, 0.27, tolex, 0.02), 0, 0.23, 0));
  const grill = mesh(new THREE.PlaneGeometry(0.5, 0.3), fabricMaterial("#3b3a36", 10, 6, 0.95), false);
  g.add(at(grill, 0, 0.2, 0.136));
  g.add(at(box(0.08, 0.025, 0.004, M.gold), -0.18, 0.31, 0.138));
  g.add(at(box(0.5, 0.06, 0.004, mat("#c8c2b0", 0.4, 0.6)), 0, 0.4, 0.137));
  for (let i = 0; i < 6; i++) g.add(at(cyl(0.011, 0.011, 0.02, M.black, 12), -0.18 + i * 0.07, 0.4, 0.145).rotateX(Math.PI / 2));
  g.add(at(rbox(0.16, 0.025, 0.04, M.black, 0.01), 0, 0.47, 0));
  return g;
}

// a synth on an X stand; faces +z
export function synth() {
  const g = new THREE.Group();
  const y = 0.82;
  g.add(at(rbox(1.04, 0.08, 0.34, mat("#1b1c20", 0.4, 0.4), 0.015), 0, y, 0));
  for (const s of [-1, 1]) g.add(at(rbox(0.04, 0.1, 0.36, M.walnut, 0.01), s * 0.54, y + 0.005, 0));
  const nW = 29;
  const wk = new THREE.InstancedMesh(new THREE.BoxGeometry(0.029, 0.02, 0.14), mat("#f4f2ec", 0.3), nW);
  const m4 = new THREE.Matrix4();
  for (let i = 0; i < nW; i++) wk.setMatrixAt(i, m4.makeTranslation(-0.44 + i * 0.0315, y + 0.045, 0.09));
  g.add(wk);
  const pattern = [1, 1, 0, 1, 1, 1, 0];
  const blacks: number[] = [];
  for (let i = 0; i < nW - 1; i++) if (pattern[i % 7]) blacks.push(i);
  const bk = new THREE.InstancedMesh(new THREE.BoxGeometry(0.017, 0.024, 0.085), mat("#111", 0.3), blacks.length);
  blacks.forEach((i, k) => bk.setMatrixAt(k, m4.makeTranslation(-0.44 + i * 0.0315 + 0.0157, y + 0.058, 0.06)));
  g.add(bk);
  const kn = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.01, 0.011, 0.018, 10), mat("#d0d3d8", 0.35, 0.6), 14);
  for (let i = 0; i < 14; i++) kn.setMatrixAt(i, m4.makeTranslation(-0.42 + i * 0.065, y + 0.05, -0.1));
  g.add(kn);
  g.add(at(mesh(new THREE.PlaneGeometry(0.12, 0.04), new THREE.MeshStandardMaterial({ color: "#000", emissive: "#ff6a2a", emissiveIntensity: 2.2 }), false), 0.3, y + 0.041, -0.03).rotateX(-Math.PI / 2));
  for (const sx of [-0.3, 0.3]) for (const r of [0.6, -0.6]) {
    const bar = cyl(0.014, 0.014, 0.95, M.satin, 8);
    bar.position.set(sx, 0.4, 0);
    bar.rotation.x = r;
    g.add(bar);
  }
  for (const sx of [-0.3, 0.3]) g.add(at(cyl(0.012, 0.012, 0.7, M.satin, 8), sx, y - 0.05, 0).rotateZ(Math.PI / 2).rotateZ(0));
  return g;
}

// a drum kit; the drummer sits at -z, the bass drum's head faces +z
export function drumKit() {
  const g = new THREE.Group();
  const shell = new THREE.MeshPhysicalMaterial({ color: "#16305e", roughness: 0.25, metalness: 0.5, clearcoat: 1, clearcoatRoughness: 0.1 });
  const head = mat("#e8e4da", 0.6);
  const drum = (r: number, h: number) => mesh(new THREE.CylinderGeometry(r, r, h, 36), [shell, head, head]);
  const bass = drum(0.28, 0.42);
  bass.rotation.x = Math.PI / 2;
  g.add(at(bass, 0, 0.29, 0));
  g.add(at(mesh(new THREE.TorusGeometry(0.285, 0.014, 8, 40), M.chrome), 0, 0.29, 0.21));
  g.add(at(mesh(new THREE.TorusGeometry(0.285, 0.014, 8, 40), M.chrome), 0, 0.29, -0.21));
  const logo = mesh(new THREE.CircleGeometry(0.09, 32), mat("#16305e", 0.4), false);
  g.add(at(logo, 0, 0.27, 0.212));
  for (const [x, y, z, r, h] of [[-0.15, 0.74, -0.05, 0.13, 0.17], [0.15, 0.76, -0.05, 0.14, 0.18]]) {
    const t = drum(r, h);
    t.position.set(x, y, z);
    t.rotation.x = -0.35;
    g.add(t);
  }
  const ft = drum(0.18, 0.32);
  g.add(at(ft, 0.5, 0.48, -0.3));
  for (let i = 0; i < 3; i++) g.add(at(cyl(0.008, 0.008, 0.34, M.chrome, 6), 0.5 + Math.cos(i * 2.1) * 0.2, 0.17, -0.3 + Math.sin(i * 2.1) * 0.2));
  const sn = drum(0.17, 0.13);
  sn.rotation.x = -0.15;
  g.add(at(sn, -0.38, 0.62, -0.32));
  const stand = (x: number, z: number, h: number) => {
    g.add(at(cyl(0.01, 0.012, h, M.chrome, 8), x, h / 2, z));
    for (let i = 0; i < 3; i++) {
      const l = cyl(0.006, 0.006, 0.3, M.chrome, 6);
      l.position.set(x + Math.cos(i * 2.1) * 0.11, 0.08, z + Math.sin(i * 2.1) * 0.11);
      l.rotation.set(Math.sin(i * 2.1) * 0.9, 0, -Math.cos(i * 2.1) * 0.9);
      g.add(l);
    }
  };
  stand(-0.38, -0.32, 0.55);
  const cym = (r: number) => mesh(new THREE.CylinderGeometry(r * 0.1, r, 0.025, 40), M.gold);
  const hh1 = cym(0.18), hh2 = cym(0.18);
  g.add(at(hh1, -0.66, 0.88, -0.2), at(hh2, -0.66, 0.86, -0.2));
  hh2.rotation.x = Math.PI;
  stand(-0.66, -0.2, 0.88);
  const crash = cym(0.23);
  crash.rotation.set(-0.35, 0, 0.25);
  g.add(at(crash, -0.5, 1.3, 0.12));
  stand(-0.5, 0.12, 1.28);
  const ride = cym(0.26);
  ride.rotation.set(-0.3, 0, -0.2);
  g.add(at(ride, 0.62, 1.12, 0.05));
  stand(0.62, 0.05, 1.1);
  g.add(at(cyl(0.17, 0.17, 0.08, fabricMaterial("#18181a", 2, 2), 24), 0, 0.5, -0.7));
  stand(0, -0.7, 0.46);
  return g;
}

// a large-diaphragm microphone with a pop filter on a boom stand; the mic hangs at +z of the stand
export function micStand() {
  const g = new THREE.Group();
  for (let i = 0; i < 3; i++) {
    const l = cyl(0.008, 0.008, 0.36, M.black, 6);
    l.position.set(Math.cos(i * 2.1) * 0.14, 0.06, Math.sin(i * 2.1) * 0.14);
    l.rotation.set(Math.sin(i * 2.1) * 1.2, 0, -Math.cos(i * 2.1) * 1.2);
    g.add(l);
  }
  g.add(at(cyl(0.012, 0.012, 1.35, M.black, 10), 0, 0.68, 0));
  const boom = cyl(0.009, 0.009, 0.62, M.black, 8);
  boom.position.set(0, 1.4, 0.2);
  boom.rotation.x = Math.PI / 2 - 0.25;
  g.add(boom);
  g.add(at(mesh(new THREE.TorusGeometry(0.045, 0.004, 8, 24), M.chrome), 0, 1.45, 0.45));
  g.add(at(cyl(0.028, 0.028, 0.12, M.gold, 20), 0, 1.4, 0.45));
  g.add(at(mesh(new THREE.SphereGeometry(0.03, 20, 14), mat("#cfd2d8", 0.35, 1.0)), 0, 1.47, 0.45));
  const pf = mesh(new THREE.CircleGeometry(0.075, 28), new THREE.MeshStandardMaterial({ color: "#111", transparent: true, opacity: 0.55, side: THREE.DoubleSide, roughness: 1 }), false);
  pf.position.set(0, 1.43, 0.58);
  g.add(pf, at(mesh(new THREE.TorusGeometry(0.075, 0.005, 6, 28), M.black), 0, 1.43, 0.58));
  return g;
}

export function cable(points: [number, number, number][], r = 0.008) {
  const c = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)));
  return mesh(new THREE.TubeGeometry(c, Math.max(16, points.length * 10), r, 6, false), M.rubber, false);
}
export function cableCoil(x: number, z: number, r = 0.16) {
  const g = new THREE.Group();
  for (let i = 0; i < 3; i++) {
    const t = mesh(new THREE.TorusGeometry(r - i * 0.012, 0.007, 6, 36), M.rubber, false);
    t.rotation.x = Math.PI / 2;
    t.position.set(x + i * 0.01, 0.008 + i * 0.006, z);
    g.add(t);
  }
  return g;
}

// an interior partition along +x from 0 to len: a solid plaster lower part with a walnut rail, glass above,
// a header beam on top, black posts; `doors` are [from, to] gaps (in metres along the wall)
export function partition(len: number, wallMat: THREE.Material, doors: [number, number][] = [], h = 2.7, solid = 1.0) {
  const g = new THREE.Group();
  const T = 0.12;
  const fm = mat("#17181b", 0.35, 0.8);
  const glass = new THREE.MeshPhysicalMaterial({ color: "#d4e8ef", roughness: 0.05, transparent: true, opacity: 0.13,
    envMapIntensity: 1.6, depthWrite: false, side: THREE.DoubleSide, clearcoat: 1 });
  const cuts: [number, number][] = [];
  let x = 0;
  for (const [a, b] of [...doors].sort((p, q) => p[0] - q[0])) { if (a > x) cuts.push([x, a]); x = b; }
  if (x < len) cuts.push([x, len]);
  for (const [a, b] of cuts) {
    const w = b - a, cx = (a + b) / 2;
    g.add(at(box(w, solid, T, wallMat), cx, solid / 2, 0));
    g.add(at(box(w + 0.02, 0.04, T + 0.04, M.walnut), cx, solid + 0.02, 0));
    const pane = new THREE.Mesh(new THREE.PlaneGeometry(w, h - solid - 0.12), glass);
    pane.position.set(cx, solid + 0.04 + (h - solid - 0.12) / 2, 0);
    pane.renderOrder = 3;
    g.add(pane);
    const n = Math.max(1, Math.round(w / 1.2));
    for (let i = 0; i <= n; i++) g.add(at(box(0.04, h - solid, 0.06, fm), a + (w * i) / n, solid + (h - solid) / 2, 0));
  }
  for (const [a, b] of doors) for (const p of [a, b]) g.add(at(box(0.06, h, T + 0.02, fm), p, h / 2, 0));
  g.add(at(box(len, 0.1, T + 0.02, fm), len / 2, h - 0.05, 0));
  g.add(at(box(len + 0.02, 0.03, T + 0.06, wallMat), len / 2, h + 0.015, 0)); // the cut top
  return g;
}

// a lit room sign (Hebrew), faces +z
export function roomSign(text: string, w = 1.0) {
  const t = canvasTex(512, 96, (c) => {
    c.fillStyle = "#141416";
    c.fillRect(0, 0, 512, 96);
    c.fillStyle = "#ffe3b8";
    c.font = "bold 50px -apple-system, Arial, sans-serif";
    c.textAlign = "center";
    c.direction = "rtl";
    c.fillText(text, 256, 66);
  });
  const m = new THREE.MeshStandardMaterial({ map: t, emissiveMap: t, emissive: "#ffffff", emissiveIntensity: 0.9, roughness: 0.5 });
  const g = new THREE.Group();
  g.add(at(rbox(w + 0.04, w * 0.19 + 0.04, 0.04, M.black, 0.01), 0, 0, 0));
  g.add(at(mesh(new THREE.PlaneGeometry(w, w * 0.1875), m, false), 0, 0, 0.021));
  return g;
}
