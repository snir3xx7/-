import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { CSS2DObject, CSS2DRenderer } from "three/examples/jsm/renderers/CSS2DRenderer.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import * as SkeletonUtils from "three/examples/jsm/utils/SkeletonUtils.js";
import { RGBELoader } from "three/examples/jsm/loaders/RGBELoader.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { GTAOPass } from "three/examples/jsm/postprocessing/GTAOPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { ShaderPass } from "three/examples/jsm/postprocessing/ShaderPass.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { SMAAPass } from "three/examples/jsm/postprocessing/SMAAPass.js";
import { HorizontalTiltShiftShader } from "three/examples/jsm/shaders/HorizontalTiltShiftShader.js";
import { VerticalTiltShiftShader } from "three/examples/jsm/shaders/VerticalTiltShiftShader.js";
import { api } from "./api";
import { usePoll } from "./ui";
import { dur, ProgressHead } from "./AgentTimeline";

// The virtual studio in real 3D (three.js): a production studio with a brick wall, parquet, a green-screen set,
// desks, monitors, a sound console, the Mac that renders, warm lamps and soft shadows. Every agent is an animated
// robot at its station: it waves when a task starts, works while it runs (walks its beat or nods at its screen),
// gives a thumbs-up when it is done and shakes its head when it failed. Its screens light up while it works.
// The data is the same as the agents' time line (/activity); nothing here changes a project.
// Models and textures are CC0 and ship with the app (public/studio3d, see CREDITS.txt): nothing is loaded from
// the internet. Without WebGL the caller shows the flat drawing (StudioRoom.tsx) instead.

const A = "/studio3d/";
const W = 10; // room width (x), metres
const D = 8; // room depth (z)
const H = 3.2; // wall height

type Kind = "grid" | "board" | "timeline" | "wave" | "graph" | "script" | "check" | "film" | "progress" | "none";
type Station = {
  lane: string; at: [number, number]; face: number; tint: string; walk?: [number, number][]; screen: Kind; seat?: boolean;
};
// face: the direction the robot looks (radians around y; 0 = towards the viewer's side, +z)
const STATIONS: Station[] = [
  { lane: "visual", at: [1.35, 1.95], face: Math.PI, tint: "#c58cff", screen: "grid" },
  { lane: "director", at: [3.3, 2.0], face: 0, tint: "#e8833a", walk: [[2.8, 2.1], [4.0, 2.2]], screen: "board" },
  { lane: "video_operator", at: [3.75, 4.95], face: -Math.PI / 2, tint: "#4a90d9", screen: "none" },
  { lane: "film_editor", at: [5.6, 4.15], face: Math.PI, tint: "#25d0a5", screen: "timeline" },
  { lane: "sound_editor", at: [8.3, 3.05], face: Math.PI, tint: "#f5b84b", screen: "wave" },
  { lane: "producer", at: [7.1, 5.55], face: 0.35, tint: "#7aa2ff", walk: [[6.6, 5.7], [7.7, 5.4]], screen: "progress" },
  { lane: "reviewer", at: [8.45, 5.2], face: -0.9, tint: "#9aa0a6", screen: "none" },
  { lane: "preprod", at: [1.05, 6.15], face: 0, tint: "#d9534f", screen: "script" },
  { lane: "writer", at: [1.95, 6.15], face: 0, tint: "#5cb85c", screen: "script" },
  { lane: "prompt_engineer", at: [2.85, 6.15], face: 0, tint: "#9b59b6", screen: "script" },
  { lane: "video_analyst", at: [4.6, 6.6], face: 0, tint: "#4ac0d9", screen: "graph" },
  { lane: "qc", at: [6.45, 6.95], face: 0, tint: "#e0e0e0", screen: "check" },
  { lane: "delivery", at: [8.55, 6.95], face: 0, tint: "#ff7a7a", screen: "film" },
];
const NAMES: Record<string, string> = {
  producer: "מפיק ראשי", reviewer: "בודק דרישות", preprod: "קדם־הפקה", director: "במאי", visual: "מעצב חזותי",
  writer: "תסריטאי", prompt_engineer: "כותב פרומפטים", sound_editor: "עורך סאונד", video_analyst: "אנליסט וידאו",
  video_operator: "מפעיל וידאו", qc: "בקר איכות", film_editor: "עורך קולנועי", delivery: "אחראי מסירה",
};
const ST: Record<string, string> = { waiting: "ממתין", done: "הסתיים", running: "עובד עכשיו", failed: "נכשל", cancelled: "בוטל", queued: "בתור" };
const cut = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

export function webglOk(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(window.WebGL2RenderingContext && c.getContext("webgl2"));
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------- small builders
function mat(color: string, rough = 0.7, metal = 0.0) {
  return new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal });
}
function boxMesh(w: number, h: number, d: number, m: THREE.Material) {
  const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m);
  b.castShadow = true;
  b.receiveShadow = true;
  return b;
}
function shadows(o: THREE.Object3D) {
  o.traverse((c: any) => {
    if (c.isMesh) {
      c.castShadow = true;
      c.receiveShadow = true;
    }
  });
  return o;
}

// a screen: a canvas that is drawn again while its agent works (what the agent "is looking at")
class Screen {
  canvas = document.createElement("canvas");
  ctx: CanvasRenderingContext2D;
  tex: THREE.CanvasTexture;
  mat: THREE.MeshBasicMaterial;
  on = false;
  t = 0;
  constructor(public kind: Kind, w = 256, h = 150) {
    this.canvas.width = w;
    this.canvas.height = h;
    this.ctx = this.canvas.getContext("2d")!;
    this.tex = new THREE.CanvasTexture(this.canvas);
    this.tex.colorSpace = THREE.SRGBColorSpace;
    this.mat = new THREE.MeshBasicMaterial({ map: this.tex, toneMapped: false });
    this.mat.color.setScalar(1.35);
    this.draw();
  }
  draw(extra?: { pct?: number; line?: string; state?: string }) {
    const { ctx: c, canvas: cv } = this;
    const w = cv.width, h = cv.height, t = this.t;
    c.fillStyle = this.on ? "#0d1426" : "#07090d";
    c.fillRect(0, 0, w, h);
    if (!this.on && this.kind !== "progress") {
      c.fillStyle = "rgba(255,255,255,.05)";
      c.fillRect(0, 0, w * 0.55, h * 0.35);
      this.tex.needsUpdate = true;
      return;
    }
    const k = this.kind;
    if (k === "grid") {
      const cols = ["#e8833a", "#4a90d9", "#9b59b6", "#25d0a5", "#f0c419", "#d9534f"];
      for (let i = 0; i < 6; i++) {
        c.fillStyle = cols[(i + Math.floor(t)) % 6];
        c.fillRect(12 + (i % 3) * 80, 14 + Math.floor(i / 3) * 66, 72, 58);
      }
    } else if (k === "timeline") {
      c.fillStyle = "#1b2540";
      c.fillRect(0, h * 0.55, w, h * 0.45);
      const cols = ["#f0c419", "#25d0a5", "#e8833a", "#7aa2ff"];
      for (let r = 0; r < 3; r++) for (let i = 0; i < 5; i++) {
        c.fillStyle = cols[(i + r) % 4];
        c.fillRect(8 + i * 50, h * 0.6 + r * 18, 44, 13);
      }
      c.fillStyle = "#334";
      c.fillRect(30, 10, 196, 70);
      c.fillStyle = "#ff4d4d";
      c.fillRect(((t * 40) % w), h * 0.55, 2, h * 0.45);
    } else if (k === "wave") {
      c.strokeStyle = "#f5b84b";
      c.lineWidth = 2;
      c.beginPath();
      for (let x = 0; x < w; x++) {
        const y = h / 2 + Math.sin(x / 7 + t * 6) * 22 * Math.sin(x / 40 + t) + Math.sin(x / 3 + t * 11) * 6;
        x ? c.lineTo(x, y) : c.moveTo(x, y);
      }
      c.stroke();
    } else if (k === "graph") {
      for (let i = 0; i < 8; i++) {
        const v = 0.3 + 0.6 * Math.abs(Math.sin(i * 1.7 + t * 1.5));
        c.fillStyle = "#7aa2ff";
        c.fillRect(14 + i * 29, h - 12 - v * (h - 30), 20, v * (h - 30));
      }
    } else if (k === "script" || k === "board") {
      c.fillStyle = k === "board" ? "#f4f1e8" : "#0d1426";
      c.fillRect(0, 0, w, h);
      c.fillStyle = k === "board" ? "#888" : "#9fb3e8";
      const n = Math.floor((t * 3) % 9) + 1;
      for (let i = 0; i < Math.min(n, 8); i++) c.fillRect(w - 16 - (40 + ((i * 53) % 130)), 12 + i * 16, 40 + ((i * 53) % 130), 6);
    } else if (k === "check") {
      c.strokeStyle = "#25d0a5";
      c.lineWidth = 10;
      c.beginPath();
      c.moveTo(w * 0.32, h * 0.5);
      c.lineTo(w * 0.45, h * 0.68);
      c.lineTo(w * 0.7, h * 0.3);
      c.stroke();
      c.strokeStyle = "rgba(255,255,255,.35)";
      c.lineWidth = 2;
      c.strokeRect(10 + ((t * 30) % (w - 60)), 20, 40, h - 40);
    } else if (k === "film") {
      c.fillStyle = "#222";
      c.fillRect(0, 30, w, h - 60);
      for (let i = -1; i < 7; i++) {
        const x = ((i * 44 + t * 50) % (w + 44)) - 22;
        c.fillStyle = ["#e8833a", "#4a90d9", "#25d0a5", "#9b59b6"][(i + 8) % 4];
        c.fillRect(x, 42, 36, h - 84);
      }
    } else if (k === "progress") {
      const pct = extra?.pct ?? 0;
      c.fillStyle = extra?.state === "running" ? "#0f1a33" : "#0b0f1a";
      c.fillRect(0, 0, w, h);
      c.direction = "rtl";
      c.textAlign = "center";
      c.fillStyle = "#fff";
      c.font = `bold ${Math.round(h * 0.42)}px -apple-system, Arial, sans-serif`;
      c.fillText(extra?.state && extra.state !== "none" ? `${pct}%` : "🎬", w / 2, h * 0.5);
      c.font = `${Math.round(h * 0.11)}px -apple-system, Arial, sans-serif`;
      c.fillStyle = "#cfd6ea";
      c.fillText(cut(extra?.line || "", 34), w / 2, h * 0.7);
      c.fillStyle = "#26304a";
      c.fillRect(w * 0.1, h * 0.8, w * 0.8, h * 0.05);
      c.fillStyle = "#25d0a5";
      c.fillRect(w * 0.9 - w * 0.8 * (pct / 100), h * 0.8, w * 0.8 * (pct / 100), h * 0.05);
    }
    this.tex.needsUpdate = true;
  }
}

function monitor(scr: Screen, w = 0.62, h = 0.38) {
  const g = new THREE.Group();
  const dark = mat("#15171c", 0.4, 0.5);
  const stand = boxMesh(0.05, 0.3, 0.05, dark);
  stand.position.y = 0.15;
  const base = boxMesh(0.24, 0.02, 0.16, dark);
  const panel = boxMesh(w, h, 0.03, dark);
  panel.position.y = 0.3 + h / 2 - 0.05;
  const face = new THREE.Mesh(new THREE.PlaneGeometry(w - 0.03, h - 0.03), scr.mat);
  face.position.set(0, panel.position.y, 0.016);
  g.add(stand, base, panel, face);
  return g;
}

type Robot = {
  st: Station; root: THREE.Object3D; mixer: THREE.AnimationMixer; actions: Record<string, THREE.AnimationAction>;
  cur?: THREE.AnimationAction; state: string; tag: HTMLDivElement; bubble: HTMLDivElement; badge: HTMLSpanElement;
  pos: THREE.Vector3; leg: number; moving: boolean; once?: boolean; screens: Screen[]; wrap: HTMLDivElement; lab: CSS2DObject;
};

function play(r: Robot, name: string, once = false) {
  const next = r.actions[name];
  if (!next || (r.cur === next && !once)) return;
  next.reset();
  next.setLoop(once ? THREE.LoopOnce : THREE.LoopRepeat, once ? 1 : Infinity);
  next.clampWhenFinished = once;
  next.enabled = true;
  next.setEffectiveWeight(1);
  if (r.cur) r.cur.crossFadeTo(next, 0.3, false);
  next.play();
  r.cur = next;
  r.once = once;
}

// ---------------------------------------------------------------- the scene
function buildScene(host: HTMLDivElement, onPick: (lane: string) => void) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  host.appendChild(renderer.domElement);
  const labels = new CSS2DRenderer();
  labels.domElement.className = "r3-labels";
  host.appendChild(labels.domElement);

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.35;
  new RGBELoader().load(`${A}studio_1k.hdr`, (hdr) => {
    hdr.mapping = THREE.EquirectangularReflectionMapping;
    scene.environment = pmrem.fromEquirectangular(hdr).texture;
    scene.environmentIntensity = 0.75;
    hdr.dispose();
  });

  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 5, 70);
  const target = new THREE.Vector3(W / 2, 0.9, D / 2);
  camera.position.copy(target).add(new THREE.Vector3(1, 0.82, 1).normalize().multiplyScalar(30));
  camera.lookAt(target);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(target);
  controls.enableDamping = true;
  controls.enablePan = false;
  controls.minZoom = 0.8;
  controls.maxZoom = 2.6;
  controls.minPolarAngle = 0.55;
  controls.maxPolarAngle = 1.2;
  const az = Math.atan2(1, 1);
  controls.minAzimuthAngle = az - 0.6;
  controls.maxAzimuthAngle = az + 0.6;
  controls.update();

  // light: warm lamps, a soft key light with shadows, a little fill
  scene.add(new THREE.HemisphereLight("#c9d4ff", "#4a3a2e", 1.0));
  const key = new THREE.DirectionalLight("#ffeedd", 2.3);
  key.position.set(W + 4, 9, D + 6);
  key.target.position.copy(target);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.camera.left = -9;
  key.shadow.camera.right = 9;
  key.shadow.camera.top = 9;
  key.shadow.camera.bottom = -9;
  key.shadow.bias = -0.0004;
  key.shadow.normalBias = 0.02;
  key.shadow.radius = 4;
  scene.add(key, key.target);

  // textures (CC0, Poly Haven)
  const tl = new THREE.TextureLoader();
  const texSet = (name: string, rx: number, ry: number) => {
    const out: Record<string, THREE.Texture> = {};
    for (const k of ["diff", "nor", "rough"]) {
      const t = tl.load(`${A}tex/${name}_${k}.webp`);
      t.wrapS = t.wrapT = THREE.RepeatWrapping;
      t.repeat.set(rx, ry);
      t.anisotropy = 8;
      if (k === "diff") t.colorSpace = THREE.SRGBColorSpace;
      out[k] = t;
    }
    return new THREE.MeshStandardMaterial({ map: out.diff, normalMap: out.nor, roughnessMap: out.rough, roughness: name.includes("floor") ? 0.6 : 1 });
  };
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(W, D), texSet("wood_floor", W / 2.2, D / 2.2));
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(W / 2, 0, D / 2);
  floor.receiveShadow = true;
  const brick = boxMesh(W + 0.2, H, 0.2, texSet("brick_wall_10", W / 2.2, H / 2.2));
  brick.position.set(W / 2 - 0.1, H / 2, -0.1);
  const wood = boxMesh(0.2, H, D, texSet("dark_wooden_planks", D / 2.4, H / 2.4));
  wood.position.set(-0.1, H / 2, D / 2);
  const slab = boxMesh(W + 0.2, 0.12, D + 0.2, mat("#2a2018", 0.9));
  slab.position.set(W / 2 - 0.1, -0.075, D / 2 - 0.1); // top just under the floor (coplanar = z-fighting)
  scene.add(floor, brick, wood, slab);
  const cream = mat("#bdb4a5", 0.9);
  const cap1 = boxMesh(W + 0.24, 0.06, 0.24, cream);
  cap1.position.set(W / 2 - 0.1, H + 0.03, -0.1);
  const cap2 = boxMesh(0.24, 0.06, D + 0.04, cream);
  cap2.position.set(-0.1, H + 0.03, D / 2 + 0.02);
  const plinth = boxMesh(W + 0.5, 0.28, D + 0.5, mat("#a89f90", 0.85));
  plinth.position.set(W / 2 - 0.1, -0.26, D / 2 - 0.05);
  scene.add(cap1, cap2, plinth);
  const sh = document.createElement("canvas");
  sh.width = sh.height = 128;
  const shc = sh.getContext("2d")!;
  const gr = shc.createRadialGradient(64, 64, 10, 64, 64, 64);
  gr.addColorStop(0, "rgba(0,0,0,.55)");
  gr.addColorStop(1, "rgba(0,0,0,0)");
  shc.fillStyle = gr;
  shc.fillRect(0, 0, 128, 128);
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(W * 1.9, D * 1.9),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(sh), transparent: true, depthWrite: false }));
  ground.rotation.x = -Math.PI / 2;
  ground.position.set(W / 2 + 0.6, -0.41, D / 2 + 0.6);
  scene.add(ground);
  // the window: a city at night, lit windows that change now and then
  const city = document.createElement("canvas");
  city.width = 512;
  city.height = 384;
  const cc = city.getContext("2d")!;
  const sky = cc.createLinearGradient(0, 0, 0, 384);
  sky.addColorStop(0, "#0b1230");
  sky.addColorStop(0.7, "#3a2a5a");
  sky.addColorStop(1, "#f08a4b");
  cc.fillStyle = sky;
  cc.fillRect(0, 0, 512, 384);
  let bx = 0;
  while (bx < 512) {
    const bw = 30 + Math.random() * 60, bh = 120 + Math.random() * 220;
    cc.fillStyle = `hsl(230, 25%, ${8 + Math.random() * 8}%)`;
    cc.fillRect(bx, 384 - bh, bw, bh);
    for (let y = 384 - bh + 8; y < 376; y += 14) for (let x = bx + 5; x < bx + bw - 6; x += 10)
      if (Math.random() < 0.38) { cc.fillStyle = Math.random() < 0.8 ? "#ffd48a" : "#9fd0ff"; cc.fillRect(x, y, 5, 7); }
    bx += bw + 4;
  }
  const cityT = new THREE.CanvasTexture(city);
  cityT.colorSpace = THREE.SRGBColorSpace;
  const winM = new THREE.MeshBasicMaterial({ map: cityT, toneMapped: false });
  winM.color.setScalar(1.15);
  const win = new THREE.Mesh(new THREE.PlaneGeometry(1.9, 1.35), winM);
  win.position.set(1.45, 1.95, 0.012);
  const frameM = mat("#151515", 0.4, 0.7);
  const fr = [boxMesh(2.02, 0.07, 0.08, frameM), boxMesh(2.02, 0.07, 0.08, frameM), boxMesh(0.07, 1.45, 0.08, frameM),
    boxMesh(0.07, 1.45, 0.08, frameM), boxMesh(0.04, 1.4, 0.06, frameM), boxMesh(1.95, 0.04, 0.06, frameM)];
  fr[0].position.set(1.45, 2.66, 0.04); fr[1].position.set(1.45, 1.24, 0.04);
  fr[2].position.set(0.47, 1.95, 0.04); fr[3].position.set(2.43, 1.95, 0.04);
  fr[4].position.set(1.45, 1.95, 0.03); fr[5].position.set(1.45, 1.95, 0.03);
  const sill = boxMesh(2.1, 0.05, 0.22, mat("#d9cfbd", 0.7));
  sill.position.set(1.45, 1.2, 0.1);
  scene.add(win, ...fr, sill);
  const moon = new THREE.PointLight("#9fb6ff", 1.2, 4, 1.5);
  moon.position.set(1.45, 1.9, 0.6);
  scene.add(moon);
  // acoustic panels on the wooden wall
  for (let i = 0; i < 3; i++) {
    const ap = boxMesh(0.06, 0.7, 0.5, mat("#2b2f38", 1.0));
    ap.position.set(0.03, 1.8, 6.85 + (i % 2) * 0.0 + i * 0.0 + (i - 1) * 0.55);
    if (i === 1) ap.position.y = 1.0;
    scene.add(ap);
  }
  // a rug in the producer's corner
  const rug = new THREE.Mesh(new THREE.CircleGeometry(1.25, 48), mat("#5b3a4a", 1.0));
  rug.rotation.x = -Math.PI / 2;
  rug.position.set(7.0, 0.004, 5.15);
  rug.receiveShadow = true;
  scene.add(rug);
  // skirting boards
  const skirt = mat("#1c1410", 0.6);
  const sk1 = boxMesh(W, 0.1, 0.03, skirt);
  sk1.position.set(W / 2, 0.05, 0.015);
  const sk2 = boxMesh(0.03, 0.1, D, skirt);
  sk2.position.set(0.015, 0.05, D / 2);
  scene.add(sk1, sk2);

  // green-screen set on the left wall, with a curved floor
  const green = mat("#1f9a50", 0.95);
  const gs = new THREE.Mesh(new THREE.PlaneGeometry(2.6, 2.7), green);
  gs.rotation.y = Math.PI / 2;
  gs.position.set(0.02, 1.35, 5.1);
  const gf = new THREE.Mesh(new THREE.PlaneGeometry(1.7, 2.6), green);
  gf.rotation.x = -Math.PI / 2;
  gf.position.set(0.85, 0.005, 5.1);
  gf.receiveShadow = true;
  scene.add(gs, gf);
  // two softboxes lighting the set
  const softbox = (x: number, z: number, ry: number) => {
    const g = new THREE.Group();
    const pole = boxMesh(0.04, 1.7, 0.04, mat("#222", 0.4, 0.6));
    pole.position.y = 0.85;
    const boxM = new THREE.MeshStandardMaterial({ color: "#fff", emissive: "#fff4dc", emissiveIntensity: 1.3 });
    const sb = boxMesh(0.55, 0.55, 0.12, mat("#1a1a1a", 0.6));
    sb.position.y = 1.75;
    const face = new THREE.Mesh(new THREE.PlaneGeometry(0.5, 0.5), boxM);
    face.position.set(0, 1.75, 0.065);
    for (const a of [0, 2.1, 4.2]) {
      const leg = boxMesh(0.03, 0.03, 0.45, mat("#222", 0.4, 0.6));
      leg.position.set(Math.sin(a) * 0.18, 0.02, Math.cos(a) * 0.18);
      leg.rotation.y = a;
      g.add(leg);
    }
    g.add(pole, sb, face);
    g.position.set(x, 0, z);
    g.rotation.y = ry;
    const l = new THREE.PointLight("#fff1d6", 3, 4, 1.6);
    l.position.set(x + 0.2, 1.7, z);
    scene.add(g, l);
  };
  softbox(1.6, 3.7, -2.2);
  softbox(1.7, 6.5, -1.0);

  // moodboard on the left wall (the visual designer's references)
  const mb = document.createElement("canvas");
  mb.width = 512;
  mb.height = 256;
  const mc = mb.getContext("2d")!;
  mc.fillStyle = "#e9e4d8";
  mc.fillRect(0, 0, 512, 256);
  const mcol = ["#e8833a", "#4a90d9", "#9b59b6", "#25d0a5", "#f0c419", "#d9534f", "#334", "#a67c52"];
  for (let i = 0; i < 8; i++) {
    mc.fillStyle = mcol[i];
    mc.fillRect(16 + (i % 4) * 124, 16 + Math.floor(i / 4) * 120, 108, 104);
    mc.fillStyle = "rgba(255,255,255,.35)";
    mc.beginPath();
    mc.arc(70 + (i % 4) * 124, 70 + Math.floor(i / 4) * 120, 22, 0, 7);
    mc.fill();
  }
  const mbt = new THREE.CanvasTexture(mb);
  mbt.colorSpace = THREE.SRGBColorSpace;
  const mboard = new THREE.Mesh(new THREE.PlaneGeometry(2.0, 1.0), new THREE.MeshStandardMaterial({ map: mbt, roughness: 0.9 }));
  mboard.rotation.y = Math.PI / 2;
  mboard.position.set(0.03, 1.75, 1.4);
  scene.add(mboard);

  // the big screen on the brick wall: how far the production is
  const wallScreen = new Screen("progress", 640, 360);
  const tvFrame = boxMesh(3.1, 1.75, 0.08, mat("#0b0c0f", 0.3, 0.6));
  tvFrame.position.set(5.2, 2.05, 0.06);
  const tv = new THREE.Mesh(new THREE.PlaneGeometry(3.0, 1.66), wallScreen.mat);
  tv.position.set(5.2, 2.05, 0.105);
  scene.add(tvFrame, tv);
  const tvGlow: THREE.PointLight | null = new THREE.PointLight("#7aa2ff", 0, 3.5, 2);
  if (tvGlow) {
    tvGlow.position.set(5.2, 2.0, 0.6);
    scene.add(tvGlow);
  }

  // on-air sign
  const onairC = document.createElement("canvas");
  onairC.width = 256;
  onairC.height = 80;
  const onairT = new THREE.CanvasTexture(onairC);
  onairT.colorSpace = THREE.SRGBColorSpace;
  const onairM = new THREE.MeshStandardMaterial({ map: onairT, emissiveMap: onairT, emissive: "#ffffff", emissiveIntensity: 0.4 });
  const onair = boxMesh(1.0, 0.32, 0.06, mat("#111", 0.5));
  onair.position.set(8.0, 2.75, 0.05);
  const onairFace = new THREE.Mesh(new THREE.PlaneGeometry(0.96, 0.29), onairM);
  onairFace.position.set(8.0, 2.75, 0.081);
  scene.add(onair, onairFace);
  const drawOnair = (live: boolean) => {
    const c = onairC.getContext("2d")!;
    c.fillStyle = live ? "#d11a1a" : "#3a1414";
    c.fillRect(0, 0, 256, 80);
    c.fillStyle = live ? "#fff" : "#a77";
    c.font = "bold 44px -apple-system, Arial, sans-serif";
    c.textAlign = "center";
    c.direction = "rtl";
    c.fillText(live ? "בהפקה" : "פנוי", 128, 56);
    onairT.needsUpdate = true;
    onairM.emissiveIntensity = live ? 1.4 : 0.25;
  };
  drawOnair(false);

  // wall sconces (warm pools of light on the brick and the wood)
  const sconce = (x: number, y: number, z: number, ry: number) => {
    const body = boxMesh(0.14, 0.22, 0.1, mat("#2a2a2a", 0.4, 0.7));
    body.position.set(x, y, z);
    body.rotation.y = ry;
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.06, 16, 12),
      new THREE.MeshStandardMaterial({ color: "#ffd9a0", emissive: "#ffcf8a", emissiveIntensity: 3 }));
    bulb.position.set(x + Math.sin(ry) * 0.09, y + 0.05, z + Math.cos(ry) * 0.09);
    const l = new THREE.PointLight("#ffbf73", 4, 3.6, 1.8);
    l.position.copy(bulb.position);
    scene.add(body, bulb, l);
  };
  sconce(3.15, 2.5, 0.06, 0);
  sconce(9.0, 2.55, 0.06, 0);
  sconce(0.06, 2.5, 3.0, Math.PI / 2);
  sconce(0.06, 2.5, 7.4, Math.PI / 2);

  // the Mac that renders: a rack by the brick wall, LEDs blink while a take renders
  const rack = boxMesh(0.75, 2.0, 0.7, mat("#1a1d24", 0.35, 0.6));
  rack.position.set(9.45, 1.0, 0.5);
  scene.add(rack);
  const leds: THREE.MeshStandardMaterial[] = [];
  for (let j = 0; j < 7; j++) {
    const slot = boxMesh(0.66, 0.2, 0.02, mat("#262b35", 0.4, 0.5));
    slot.position.set(9.45, 0.35 + j * 0.24, 0.86);
    const lm = new THREE.MeshStandardMaterial({ color: "#123", emissive: j % 2 ? "#25d0a5" : "#7aa2ff", emissiveIntensity: 0.1 });
    leds.push(lm);
    const led = new THREE.Mesh(new THREE.SphereGeometry(0.018, 8, 6), lm);
    led.position.set(9.18, 0.35 + j * 0.24, 0.875);
    scene.add(slot, led);
  }
  // sound console + speakers
  const consoleM = mat("#23262e", 0.45, 0.3);
  const desk2 = boxMesh(1.9, 0.78, 0.75, consoleM);
  desk2.position.set(8.3, 0.39, 2.4);
  const slope = boxMesh(1.85, 0.05, 0.7, mat("#2e323c", 0.4, 0.3));
  slope.position.set(8.3, 0.84, 2.4);
  slope.rotation.x = -0.18;
  scene.add(desk2, slope);
  const faders: THREE.Mesh[] = [];
  for (let k = 0; k < 12; k++) {
    const f = boxMesh(0.05, 0.03, 0.09, mat(k % 3 ? "#cfd3db" : "#f5b84b", 0.3, 0.6));
    f.position.set(7.55 + k * 0.135, 0.88, 2.45);
    f.rotation.x = -0.18;
    faders.push(f);
    scene.add(f);
  }
  for (const sx of [7.05, 9.55]) {
    const sp = boxMesh(0.34, 0.55, 0.32, mat("#111", 0.5));
    sp.position.set(sx, 1.12, 2.25);
    const st = boxMesh(0.05, 0.85, 0.05, mat("#222", 0.4, 0.6));
    st.position.set(sx, 0.42, 2.25);
    const woof = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 0.02, 24), mat("#2c2c2c", 0.6));
    woof.rotation.x = Math.PI / 2;
    woof.position.set(sx, 1.05, 2.42);
    const tw = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.045, 0.02, 20), mat("#3a3a3a", 0.4));
    tw.rotation.x = Math.PI / 2;
    tw.position.set(sx, 1.28, 2.42);
    scene.add(sp, st, woof, tw);
  }
  // tripod for the video camera on the green-screen set
  const tripod = new THREE.Group();
  for (const a of [0, 2.1, 4.2]) {
    const leg = boxMesh(0.03, 1.35, 0.03, mat("#1b1b1b", 0.4, 0.6));
    leg.position.set(Math.sin(a) * 0.22, 0.65, Math.cos(a) * 0.22);
    leg.rotation.set(Math.cos(a) * 0.3, 0, -Math.sin(a) * 0.3);
    tripod.add(leg);
  }
  const head = boxMesh(0.14, 0.08, 0.14, mat("#222", 0.4, 0.6));
  head.position.y = 1.32;
  tripod.add(head);
  tripod.position.set(3.2, 0, 4.95);
  scene.add(tripod);
  const recM = new THREE.MeshStandardMaterial({ color: "#300", emissive: "#ff2a2a", emissiveIntensity: 0 });

  // furniture loaded from the CC0 models
  const loader = new GLTFLoader();
  const models: Record<string, THREE.Object3D> = {};
  const want = ["metal_office_desk", "modern_arm_chair_01", "vintage_video_camera", "standing_chalkboard_01", "potted_plant_02",
    "wall_clock", "desk_lamp_arm_01", "classic_laptop", "clipboard", "filmstrip_projector_8mm", "boombox",
    "hanging_industrial_lamp", "sofa_02"];
  const place = (name: string, x: number, y: number, z: number, ry = 0, s: number | [number, number, number] = 1) => {
    const m = models[name];
    if (!m) return null;
    const o = m.clone(true);
    o.position.set(x, y, z);
    o.rotation.y = ry;
    if (Array.isArray(s)) o.scale.set(s[0], s[1], s[2]); else o.scale.setScalar(s);
    scene.add(shadows(o));
    return o;
  };

  // robots
  const robots: Robot[] = [];
  const screens: Record<string, Screen[]> = {};
  const addScreen = (lane: string, kind: Kind, x: number, z: number, ry: number, y = 0.79) => {
    const s = new Screen(kind);
    const m = monitor(s);
    m.position.set(x, y, z);
    m.rotation.y = ry;
    scene.add(shadows(m));
    (screens[lane] = screens[lane] || []).push(s);
    return s;
  };

  // a soft beam of light: brightest at the lamp, fading to the floor and at the edges
  const beamMat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
    uniforms: { color: { value: new THREE.Color("#ffcf8f") } },
    vertexShader: `varying float vY; varying vec3 vN; varying vec3 vV;
      void main(){ vY = uv.y; vec4 mv = modelViewMatrix * vec4(position,1.0); vN = normalize(normalMatrix*normal);
      vV = normalize(-mv.xyz); gl_Position = projectionMatrix * mv; }`,
    fragmentShader: `uniform vec3 color; varying float vY; varying vec3 vN; varying vec3 vV;
      void main(){ float edge = pow(abs(dot(vN, vV)), 1.6); float a = 0.085 * pow(vY, 1.4) * edge;
      gl_FragColor = vec4(color * a, a); }`,
  });
  // dust floating in the light
  const dustN = 260;
  const dustP = new Float32Array(dustN * 3);
  const dustSeed = new Float32Array(dustN);
  const lampsXZ = [[5.6, 3.5], [1.95, 6.7], [8.3, 2.5], [6.9, 5.0]];
  for (let i = 0; i < dustN; i++) {
    const [lx, lz] = lampsXZ[i % lampsXZ.length];
    dustP[i * 3] = lx + (Math.random() - 0.5) * 1.2;
    dustP[i * 3 + 1] = Math.random() * (H - 1.3);
    dustP[i * 3 + 2] = lz + (Math.random() - 0.5) * 1.2;
    dustSeed[i] = Math.random() * 10;
  }
  const dustG = new THREE.BufferGeometry();
  dustG.setAttribute("position", new THREE.BufferAttribute(dustP, 3));
  const dot = document.createElement("canvas");
  dot.width = dot.height = 32;
  const dc = dot.getContext("2d")!;
  const dg = dc.createRadialGradient(16, 16, 0, 16, 16, 16);
  dg.addColorStop(0, "rgba(255,230,190,1)");
  dg.addColorStop(1, "rgba(255,230,190,0)");
  dc.fillStyle = dg;
  dc.fillRect(0, 0, 32, 32);
  const dust = new THREE.Points(dustG, new THREE.PointsMaterial({ size: 0.035, map: new THREE.CanvasTexture(dot), transparent: true,
    depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.55 }));
  scene.add(dust);

  const ready = Promise.all([
    ...want.map((n) => loader.loadAsync(`${A}${n}.glb`).then((g) => { models[n] = g.scene; }).catch(() => {})),
    loader.loadAsync(`${A}RobotExpressive.glb`),
  ]).then((res) => {
    const robotG: any = res[res.length - 1];
    // desks and props
    place("metal_office_desk", 1.35, 0, 1.15, 0, [0.6, 1, 0.8]); // visual
    place("modern_arm_chair_01", 1.35, 0, 2.55, Math.PI, 0.9);
    addScreen("visual", "grid", 1.35, 1.1, 0);
    place("desk_lamp_arm_01", 0.85, 0.79, 1.0, 0.6, 1);
    place("standing_chalkboard_01", 3.3, 0, 1.15, 0, 1.15); // director's storyboard
    place("metal_office_desk", 5.6, 0, 3.45, 0, [0.85, 1, 0.85]); // editor
    addScreen("film_editor", "timeline", 5.25, 3.35, 0);
    addScreen("film_editor", "timeline", 5.95, 3.35, 0);
    place("modern_arm_chair_01", 5.6, 0, 4.75, Math.PI, 0.9);
    addScreen("sound_editor", "wave", 8.3, 2.12, 0, 0.84);
    place("boombox", 9.0, 0.83, 2.2, 0, 0.6);
    place("metal_office_desk", 1.95, 0, 6.8, 0, 1.0); // writers' table (they sit facing the room)
    for (const [lane, x, ry] of [["preprod", 1.05, 0.25], ["writer", 1.95, 0], ["prompt_engineer", 2.85, -0.25]] as [string, number, number][]) {
      place("classic_laptop", x, 0.79, 6.85, Math.PI + ry, 0.75);
      addScreen(lane, "script", x, 6.72, Math.PI + ry, 0.79).mat.side = THREE.DoubleSide;
    }
    place("clipboard", 2.5, 0.79, 6.6, 0.4, 1.2);
    place("metal_office_desk", 4.6, 0, 7.25, 0, [0.55, 1, 0.75]); // analyst
    addScreen("video_analyst", "graph", 4.6, 7.35, Math.PI);
    place("metal_office_desk", 6.45, 0, 7.6, 0, [0.55, 1, 0.75]); // qc
    addScreen("qc", "check", 6.45, 7.7, Math.PI);
    place("clipboard", 6.85, 0.79, 7.4, 2.2, 1.2);
    place("metal_office_desk", 8.55, 0, 7.6, 0, [0.55, 1, 0.75]); // delivery
    place("filmstrip_projector_8mm", 8.3, 0.79, 7.5, -1.2, 1.4);
    addScreen("delivery", "film", 8.85, 7.7, Math.PI);
    place("sofa_02", 6.9, 0, 4.55, 0, 1.0); // producer's corner
    const pt = boxMesh(1.0, 0.42, 0.55, mat("#3a2a20", 0.5));
    pt.position.set(6.9, 0.21, 5.05);
    scene.add(pt);
    place("classic_laptop", 6.75, 0.42, 5.05, 0.3, 0.7);
    screens.producer = [new Screen("progress")];
    const cam = place("vintage_video_camera", 3.2, 1.36, 4.95, -Math.PI / 2, 3.4);
    if (cam) {
      const rec = new THREE.Mesh(new THREE.SphereGeometry(0.025, 10, 8), recM);
      rec.position.set(3.2, 1.78, 5.13);
      scene.add(rec);
    }
    place("potted_plant_02", 9.45, 0, 4.2, 0.4, 1.1);
    place("potted_plant_02", 0.45, 0, 2.95, 2.0, 0.9);
    place("wall_clock", 7.05, 2.7, 0.02, 0, 1.0);
    for (const [x, z] of [[5.6, 3.5], [1.95, 6.7], [8.3, 2.5], [6.9, 5.0]] as [number, number][]) {
      place("hanging_industrial_lamp", x, H + 0.05, z, 0, 0.9);
      const l = new THREE.SpotLight("#ffe0b8", 5.5, 4.5, 0.8, 0.75, 1.6);
      l.position.set(x, H - 1.25, z);
      l.target.position.set(x, 0, z);
      scene.add(l, l.target);
      const cone = new THREE.Mesh(new THREE.ConeGeometry(0.95, H - 1.3, 40, 1, true), beamMat);
      cone.position.set(x, (H - 1.3) / 2, z);
      cone.renderOrder = 2;
      scene.add(cone);
      const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.07, 16, 10),
        new THREE.MeshStandardMaterial({ color: "#ffe2b0", emissive: "#ffd08a", emissiveIntensity: 5 }));
      bulb.position.set(x, H - 1.27, z);
      scene.add(bulb);
    }

    // the robots, one per agent, tinted in the agent's colour
    for (const st of STATIONS) {
      const root = SkeletonUtils.clone(robotG.scene);
      root.scale.setScalar(0.3);
      root.position.set(st.at[0], 0, st.at[1]);
      root.rotation.y = st.face;
      root.traverse((c: any) => {
        if (c.isMesh) {
          c.castShadow = true;
          c.receiveShadow = true;
          const ms = Array.isArray(c.material) ? c.material : [c.material];
          c.material = ms.map((m: any) => {
            const n = new THREE.MeshPhysicalMaterial({
              color: /main/i.test(m.name) ? new THREE.Color(st.tint) : m.color, roughness: /main/i.test(m.name) ? 0.32 : 0.45,
              metalness: /grey|gray/i.test(m.name) ? 0.6 : 0.15, clearcoat: 0.55, clearcoatRoughness: 0.25,
              emissive: m.emissive, emissiveMap: m.emissiveMap, map: m.map,
            } as any);
            n.name = m.name;
            return n;
          });
          if (c.material.length === 1) c.material = c.material[0];
          c.userData.lane = st.lane;
        }
      });
      const mixer = new THREE.AnimationMixer(root);
      const actions: Record<string, THREE.AnimationAction> = {};
      for (const clip of robotG.animations) actions[clip.name] = mixer.clipAction(clip);
      const tag = document.createElement("div");
      tag.className = "r3-tag";
      tag.onclick = () => onPick(st.lane);
      const badge = document.createElement("span");
      badge.className = "r3-q";
      const bubble = document.createElement("div");
      bubble.className = "r3-bubble";
      const wrap = document.createElement("div");
      wrap.className = "r3-wrap";
      wrap.append(bubble, tag, badge);
      const lab = new CSS2DObject(wrap);
      lab.position.set(0, 6.4, 0); // in robot units (scaled 0.3): just above the head
      root.add(lab);
      scene.add(root);
      const r: Robot = { st, root, mixer, actions, state: "", tag, bubble, badge, pos: root.position.clone(), leg: 0,
        moving: false, screens: screens[st.lane] || [], wrap, lab };
      mixer.addEventListener("finished", () => {
        if (r.once) play(r, "Idle");
      });
      play(r, "Idle");
      robots.push(r);
    }
  });

  // only the robots that work, wait or failed (and the one chosen or under the pointer) carry a name tag,
  // so the room stays clean; the others show theirs on hover
  let hover: string | null = null;
  let selected: string | null = null;
  const tags = () => {
    for (const r of robots) {
      const show = ["busy", "failed", "queued"].includes(r.state) || r.st.lane === selected || r.st.lane === hover;
      r.lab.visible = show; // CSS2DRenderer rewrites style.display every frame from .visible
    }
  };
  const pick = (e: MouseEvent) => {
    const rc = renderer.domElement.getBoundingClientRect();
    const v = new THREE.Vector2(((e.clientX - rc.left) / rc.width) * 2 - 1, -((e.clientY - rc.top) / rc.height) * 2 + 1);
    const rr = new THREE.Raycaster();
    rr.setFromCamera(v, camera);
    let o: any = rr.intersectObjects(robots.map((r) => r.root), true)[0]?.object;
    while (o && !o.userData.lane) o = o.parent;
    return (o?.userData.lane as string) || null;
  };
  renderer.domElement.addEventListener("pointermove", (e) => {
    const h = pick(e);
    if (h !== hover) { hover = h; renderer.domElement.style.cursor = h ? "pointer" : ""; tags(); }
  });

  // clicking a robot selects it
  const ray = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  renderer.domElement.addEventListener("click", (e) => {
    const rc = renderer.domElement.getBoundingClientRect();
    ndc.set(((e.clientX - rc.left) / rc.width) * 2 - 1, -((e.clientY - rc.top) / rc.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObjects(robots.map((r) => r.root), true)[0];
    let o: any = hit?.object;
    while (o && !o.userData.lane) o = o.parent;
    if (o?.userData.lane) onPick(o.userData.lane);
  });

  const hi = Math.min(window.innerWidth, host.clientWidth || 800) > 700;
  const composer = new EffectComposer(renderer, new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 0 }));
  composer.addPass(new RenderPass(scene, camera));
  let gtao: GTAOPass | null = null;
  if (hi) {
    gtao = new GTAOPass(scene, camera, 800, 500);
    gtao.blendIntensity = 0.85;
    gtao.updateGtaoMaterial({ radius: 0.5, distanceExponent: 1.4, thickness: 1.2, scale: 1.0, samples: 16 });
    composer.addPass(gtao);
  }
  const bloom = new UnrealBloomPass(new THREE.Vector2(800, 500), 0.42, 0.45, 0.97);
  composer.addPass(bloom);
  composer.addPass(new OutputPass());
  const tiltH = new ShaderPass(HorizontalTiltShiftShader);
  const tiltV = new ShaderPass(VerticalTiltShiftShader);
  if (hi) { composer.addPass(tiltH); composer.addPass(tiltV); }
  const grade = new ShaderPass({
    uniforms: { tDiffuse: { value: null } },
    vertexShader: "varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.0); }",
    fragmentShader: `uniform sampler2D tDiffuse; varying vec2 vUv;
      void main(){ vec4 c = texture2D(tDiffuse, vUv);
        vec3 col = c.rgb; float l = dot(col, vec3(0.299,0.587,0.114));
        col = mix(vec3(l), col, 1.12);                       // a little more colour
        col = (col - 0.5) * 1.06 + 0.5;                       // a little more contrast
        col *= vec3(1.03, 1.0, 0.96);                         // warm
        vec2 d = vUv - 0.5; col *= 1.0 - dot(d, d) * 0.9;     // vignette
        gl_FragColor = vec4(col, c.a); }`,
  });
  composer.addPass(grade);
  const smaa = new SMAAPass(800, 500);
  composer.addPass(smaa);

  const size = () => {
    const w = host.clientWidth || 800;
    const h = Math.max(320, Math.min(640, Math.round(w * 0.62)));
    renderer.setSize(w, h);
    composer.setPixelRatio(renderer.getPixelRatio());
    composer.setSize(w, h);
    labels.setSize(w, h);
    tiltH.uniforms.h.value = 1.6 / w;
    tiltV.uniforms.v.value = 1.6 / h;
    tiltH.uniforms.r.value = tiltV.uniforms.r.value = 0.5;
    const aspect = w / h;
    const view = 5.3;
    camera.left = -view * aspect;
    camera.right = view * aspect;
    camera.top = view;
    camera.bottom = -view;
    camera.updateProjectionMatrix();
  };
  size();
  const ro = new ResizeObserver(size);
  ro.observe(host);

  let live = false;
  const clock = new THREE.Clock();
  let raf = 0;
  let visible = true;
  const io = new IntersectionObserver((es) => { visible = es[0]?.isIntersecting ?? true; });
  io.observe(host);
  let screenT = 0;
  let touched = false;
  controls.addEventListener("start", () => { touched = true; });
  const baseAz = controls.getAzimuthalAngle();
  const loop = () => {
    raf = requestAnimationFrame(loop);
    if (!visible || document.hidden) return;
    const dt = Math.min(0.05, clock.getDelta());
    const now = clock.elapsedTime;
    if (!touched) {
      const k = Math.min(1, now / 3.2);
      const e = 1 - Math.pow(1 - k, 3);
      camera.zoom = 0.85 + 0.4 * e;
      camera.updateProjectionMatrix();
      const az = baseAz - 0.45 * (1 - e) + Math.sin(now / 9) * 0.07 * e;
      const rad = camera.position.clone().sub(controls.target);
      const r = Math.hypot(rad.x, rad.z);
      camera.position.set(controls.target.x + Math.sin(az) * r, camera.position.y, controls.target.z + Math.cos(az) * r);
      camera.lookAt(controls.target);
    }
    const pos = dustG.attributes.position as THREE.BufferAttribute;
    for (let i = 0; i < dustN; i++) {
      let y = pos.getY(i) + dt * (0.03 + (dustSeed[i] % 1) * 0.04);
      if (y > H - 1.3) y = 0.05;
      pos.setY(i, y);
      pos.setX(i, pos.getX(i) + Math.sin(now * 0.6 + dustSeed[i]) * dt * 0.03);
    }
    pos.needsUpdate = true;
    for (const r of robots) {
      // walkers pace their beat while they work, and go back to their place after
      const busy = r.state === "busy";
      const path = r.st.walk;
      let goal = new THREE.Vector3(r.st.at[0], 0, r.st.at[1]);
      if (busy && path) goal = new THREE.Vector3(path[r.leg][0], 0, path[r.leg][1]);
      const to = goal.clone().sub(r.root.position);
      const dist = to.length();
      if (dist > 0.05) {
        const step = Math.min(dist, dt * 0.9);
        r.root.position.add(to.normalize().multiplyScalar(step));
        r.root.rotation.y = Math.atan2(to.x, to.z);
        if (!r.moving) { play(r, "Walking"); r.moving = true; }
      } else {
        if (busy && path) r.leg = (r.leg + 1) % path.length;
        if (r.moving && !(busy && path)) {
          r.moving = false;
          r.root.rotation.y = r.st.face;
          play(r, busy ? "Yes" : "Idle");
        }
      }
      r.mixer.update(dt);
    }
    if (now - screenT > 0.25) {
      screenT = now;
      for (const list of Object.values(screens)) for (const s of list) if (s.on) { s.t = now; s.draw(); }
      for (let i = 0; i < leds.length; i++) leds[i].emissiveIntensity = live ? (Math.sin(now * 9 + i * 1.7) > 0 ? 3 : 0.2) : 0.1;
      recM.emissiveIntensity = live && robots.find((r) => r.st.lane === "video_operator")?.state === "busy" ? (Math.sin(now * 6) > 0 ? 4 : 0.5) : 0;
      if (live) faders.forEach((f, k) => { f.position.z = 2.45 + Math.sin(now * 2 + k) * 0.025; });
    }
    if (touched) controls.update();
    composer.render(dt);
    labels.render(scene, camera);
  };
  loop();

  // the data: who works now, what is on the wall
  const update = (d: any, sel: string | null) => {
    selected = sel;
    const items: any[] = d.items || [];
    const info: Record<string, any> = {};
    for (const ln of d.lanes || []) info[ln.id] = ln;
    const p = d.progress || {};
    live = p.state === "running";
    drawOnair(live);
    const pct = p.state === "done" ? 100 : p.percent ?? 0;
    const line = p.state === "done" ? "הסרט מוכן" : p.state === "waiting" ? "ממתין לאישור שלך" : live ? (p.stage_label || "בהפקה") : "האולפן פנוי";
    wallScreen.draw({ pct, line, state: p.state });
    if (tvGlow) tvGlow.intensity = live ? 2.2 : 0.6;
    for (const r of robots) {
      const lane = r.st.lane;
      const mine = items.filter((i) => i.lane === lane);
      const cur = mine.filter((i) => i.status === "running").sort((a, b) => b.start - a.start)[0];
      const last = mine.sort((a, b) => (b.end || b.start) - (a.end || a.start))[0];
      const st = cur || info[lane]?.busy ? "busy" : last?.status === "failed" ? "failed" : info[lane]?.queued ? "queued" : last ? "done" : "idle";
      if (st !== r.state) {
        const was = r.state;
        r.state = st;
        if (!r.moving) {
          if (st === "busy") { play(r, "Wave", true); setTimeout(() => { if (r.state === "busy" && !r.moving) play(r, "Yes"); }, 1400); }
          else if (st === "done" && was === "busy") play(r, "ThumbsUp", true);
          else if (st === "failed" && was) play(r, "No", true);
          else play(r, "Idle");
        }
      }
      for (const s of r.screens) {
        const on = st === "busy";
        if (s.on !== on) { s.on = on; s.draw(); }
      }
      const name = info[lane]?.name || NAMES[lane] || lane;
      r.tag.textContent = (st === "failed" ? "⚠ " : st === "done" ? "✓ " : "") + name;
      r.tag.className = `r3-tag s-${st}${sel === lane ? " on" : ""}`;
      const q = info[lane]?.queued || 0;
      r.badge.textContent = q ? `+${q}` : "";
      r.badge.style.display = q ? "" : "none";
      r.bubble.textContent = cur ? cut(cur.title, 30) : "";
      r.bubble.style.display = cur ? "" : "none";
    }
    tags();
  };

  const dispose = () => {
    cancelAnimationFrame(raf);
    ro.disconnect();
    io.disconnect();
    controls.dispose();
    composer.dispose();
    renderer.dispose();
    pmrem.dispose();
    host.innerHTML = "";
  };
  return { update, ready, dispose };
}

export default function StudioRoom3D({ pid, compact, noHead, onFail }: { pid: string; compact?: boolean; noHead?: boolean; onFail?: () => void }) {
  const [d] = usePoll(() => api.get(`/api/projects/${pid}/activity`), 3000, [pid]);
  const [sel, setSel] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const host = useRef<HTMLDivElement>(null);
  const world = useRef<ReturnType<typeof buildScene> | null>(null);
  const last = useRef<any>(null);
  const selRef = useRef<string | null>(null);
  selRef.current = sel;

  useEffect(() => {
    if (!host.current) return;
    try {
      const w = buildScene(host.current, (lane) => setSel((s) => (s === lane ? null : lane)));
      world.current = w;
      w.ready.then(() => { setLoading(false); if (last.current) w.update(last.current, selRef.current); })
        .catch(() => onFail?.());
    } catch {
      onFail?.();
    }
    return () => { world.current?.dispose(); world.current = null; };
  }, []);
  useEffect(() => {
    if (!d) return;
    last.current = d;
    if (!loading) world.current?.update(d, sel);
  }, [d, sel, loading]);

  const items: any[] = d?.items || [];
  const selItems = sel ? items.filter((i) => i.lane === sel).sort((a, b) => b.start - a.start).slice(0, 8) : [];
  const name = (id: string) => (d?.lanes || []).find((l: any) => l.id === id)?.name || NAMES[id] || id;
  return (
    <div className={`room room3d ${compact ? "compact" : ""}`}>
      {!noHead && d && <ProgressHead p={d.progress} compact={compact} />}
      <div className="r3-host" ref={host} role="img"
           aria-label={`האולפן הווירטואלי: ${(d?.lanes || []).filter((l: any) => l.busy).map((l: any) => l.name).join(", ") || "אף סוכן לא עובד כרגע"}`}>
        {loading && <div className="r3-loading">טוען את האולפן…</div>}
      </div>
      <div className="room-legend muted">
        גרירה מסובבת את החדר · גלגלת או צביטה מקרבת · לחיצה על רובוט מראה מה הוא עשה · <span className="rm-dot q">+N</span> משימות שמחכות לו בתור
      </div>
      {sel && d && (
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
