import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { CSS2DObject, CSS2DRenderer } from "three/examples/jsm/renderers/CSS2DRenderer.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import * as SkeletonUtils from "three/examples/jsm/utils/SkeletonUtils.js";
import { mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { RGBELoader } from "three/examples/jsm/loaders/RGBELoader.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { GTAOPass } from "three/examples/jsm/postprocessing/GTAOPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { ShaderPass } from "three/examples/jsm/postprocessing/ShaderPass.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { SMAAPass } from "three/examples/jsm/postprocessing/SMAAPass.js";
import { api } from "./api";
import { usePoll } from "./ui";
import { dur, ProgressHead } from "./AgentTimeline";
import * as P from "./studioProps3D";
import { BREAKS, clipFor, demoActivity, DEMO_LEN, route, SPOTS, workSteps, type P2, type RoomMode, type Step } from "./studioNav";

// The virtual studio in real 3D (three.js): a large production studio seen in a cut-away, like an architect's
// render. A recording booth behind glass (foam, drums, a microphone), a control room with a big mixing console,
// studio monitors, outboard racks with warm under-glow, a walnut slat wall with the big progress screen, a brick
// corner with a city window, a green-screen set with a camera, the writers' round table, an edit bay, guitars, a
// synth, red and grey acoustic panels, track lights washing the walls and Edison bulbs. Every agent is an animated
// robot at its station: it waves when a task starts, works while it runs (walks its beat or nods at its screen),
// gives a thumbs-up when it is done and shakes its head when it failed. Its screens light up while it works.
// The data is the same as the agents' time line (/activity); nothing here changes a project.
// Models and textures are CC0 and ship with the app (public/studio3d, see CREDITS.txt); the studio gear is drawn
// in code (studioProps3D.ts). Nothing is loaded from the internet. Without WebGL the caller shows the flat drawing.

const A = "/studio3d/";
const W = 14.6; // room width (x), metres
const D = 11.2; // room depth (z)
const H = 3.4; // wall height

type Kind = "daw" | "grid" | "board" | "timeline" | "wave" | "graph" | "script" | "check" | "film" | "progress" | "none";
type Station = {
  lane: string; at: [number, number]; face: number; tint: string; walk?: [number, number][]; screen: Kind; seat?: boolean;
};
// face: the direction the robot looks (radians around y; 0 = towards the viewer's side, +z)
const look = (x: number, z: number, tx: number, tz: number) => Math.atan2(tx - x, tz - z);
// the rooms on the right and at the front were laid out first in a smaller plan, then moved out to make
// corridors between the rooms: anything right of SX moves DX to the right, anything in front of SZ moves DZ forward
const SX = 9.4, SZ = 6.2, DX = 1.6, DZ = 1.2;
const sx = (x: number) => (x >= SX ? x + DX : x);
const sz = (z: number) => (z >= SZ ? z + DZ : z);
const RAW: Station[] = [
  { lane: "sound_editor", at: [1.0, 1.9], face: Math.PI / 4, tint: "#f5b84b", screen: "wave" }, // singing in the booth
  { lane: "film_editor", at: [6.0, 4.5], face: Math.PI, tint: "#25d0a5", screen: "timeline" }, // at the console
  { lane: "producer", at: [7.35, 4.55], face: Math.PI, tint: "#7aa2ff", walk: [[8.7, 5.5], [7.35, 4.55]], screen: "board" },
  { lane: "director", at: [5.1, 7.4], face: look(5.1, 7.4, 4.3, 6.8), tint: "#e8833a", walk: [[5.7, 7.0], [4.9, 7.7]], screen: "board" },
  { lane: "video_operator", at: [3.25, 5.0], face: -Math.PI / 2, tint: "#4a90d9", screen: "none" },
  { lane: "visual", at: [1.4, 8.6], face: -Math.PI / 2, tint: "#c58cff", screen: "grid" },
  { lane: "preprod", at: [6.55, 7.85], face: look(6.55, 7.85, 7.4, 8.0), tint: "#d9534f", screen: "script" },
  { lane: "writer", at: [7.45, 8.85], face: look(7.45, 8.85, 7.4, 8.0), tint: "#5cb85c", screen: "script" },
  { lane: "prompt_engineer", at: [8.25, 7.7], face: look(8.25, 7.7, 7.4, 8.0), tint: "#9b59b6", screen: "script" },
  { lane: "reviewer", at: [10.4, 2.3], face: 0.5, tint: "#9aa0a6", screen: "none" },
  { lane: "web_generator", at: [12.55, 3.3], face: -Math.PI / 2, tint: "#2bb3a3", screen: "grid" }, // the browser desk
  { lane: "video_analyst", at: [12.55, 5.0], face: -Math.PI / 2, tint: "#4ac0d9", screen: "graph" },
  { lane: "qc", at: [12.55, 6.7], face: -Math.PI / 2, tint: "#e0e0e0", screen: "check" },
  { lane: "delivery", at: [12.55, 8.4], face: -Math.PI / 2, tint: "#ff7a7a", screen: "film" },
];
const STATIONS: Station[] = RAW.map((st) => ({ ...st, at: [sx(st.at[0]), sz(st.at[1])],
  walk: st.walk?.map(([x, z]) => [sx(x), sz(z)] as [number, number]) }));
const NAMES: Record<string, string> = {
  producer: "מפיק ראשי", reviewer: "בודק דרישות", preprod: "קדם־הפקה", director: "במאי", visual: "מעצב חזותי",
  writer: "תסריטאי", prompt_engineer: "כותב פרומפטים", sound_editor: "עורך סאונד", video_analyst: "אנליסט וידאו",
  video_operator: "מפעיל וידאו", web_generator: "סוכן אתרים", qc: "בקר איכות", film_editor: "עורך קולנועי", delivery: "אחראי מסירה",
};
const ST: Record<string, string> = { waiting: "ממתין", done: "הסתיים", running: "עובד עכשיו", failed: "נכשל", cancelled: "בוטל", queued: "בתור" };
const cut = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + "…" : s);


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
    if (k === "daw") {
      c.fillStyle = "#151a24";
      c.fillRect(0, 0, w, h);
      const cols = ["#e8833a", "#25d0a5", "#7aa2ff", "#f0c419", "#c58cff", "#ff7a7a"];
      for (let r = 0; r < 6; r++) {
        c.fillStyle = "#1e2533";
        c.fillRect(0, 14 + r * 22, w, 20);
        for (let i = 0; i < 4; i++) {
          const x = ((i * 70 + r * 23) % (w - 40)), len = 30 + ((i * 41 + r * 17) % 50);
          c.fillStyle = cols[r];
          c.globalAlpha = 0.85;
          c.fillRect(x, 16 + r * 22, len, 16);
          c.globalAlpha = 1;
          c.fillStyle = "rgba(0,0,0,.45)";
          for (let q = 0; q < len; q += 2) c.fillRect(x + q, 24 + r * 22 - Math.abs(Math.sin(q * 0.7 + i)) * 6, 1, Math.abs(Math.sin(q * 0.7 + i)) * 12);
        }
      }
      c.fillStyle = "#fff";
      c.fillRect((t * 30) % w, 12, 2, h - 12);
    } else if (k === "grid") {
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
  // a thin-bezel display on a stand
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
  // what it is doing: a plan of steps (walk somewhere, face, act), the way there, and what it carries
  plan: string; steps: Step[]; idx: number; loopPlan: boolean; path: P2[]; arrived: boolean; holdUntil: number;
  carry: THREE.Object3D; idleSince: number; yaw: number;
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
const put = <T extends THREE.Object3D>(o: T, x: number, y: number, z: number): T => { o.position.set(x, y, z); return o; };

function buildScene(host: HTMLDivElement, onPick: (lane: string) => void) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.2;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  host.appendChild(renderer.domElement);
  const labels = new CSS2DRenderer();
  labels.domElement.className = "r3-labels";
  host.appendChild(labels.domElement);

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.3;
  new RGBELoader().load(`${A}studio_1k.hdr`, (hdr) => {
    hdr.mapping = THREE.EquirectangularReflectionMapping;
    scene.environment = pmrem.fromEquirectangular(hdr).texture;
    scene.environmentIntensity = 0.85;
    hdr.dispose();
  });

  // a long lens from the open corner: real perspective, little distortion (like an architectural cut-away)
  const camera = new THREE.PerspectiveCamera(28, 1.6, 1, 120);
  const target = new THREE.Vector3(W / 2 - 0.2, 0.6, D / 2 + 0.2);
  const camDir = new THREE.Vector3(1, 0.92, 1.12).normalize();
  let camDist = 25;
  camera.position.copy(target).addScaledVector(camDir, camDist);
  camera.lookAt(target);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(target);
  controls.enableDamping = true;
  controls.enablePan = false;
  controls.minDistance = 7;
  controls.maxDistance = 46;
  controls.minPolarAngle = 0.55;
  controls.maxPolarAngle = 1.22;
  const az = Math.atan2(camDir.x, camDir.z);
  controls.minAzimuthAngle = az - 0.65;
  controls.maxAzimuthAngle = az + 0.65;
  controls.update();

  // light: soft daylight from the open side for contact shadows; the warmth comes from the lamps in the room
  scene.add(new THREE.HemisphereLight("#e6e2ff", "#5a4434", 1.1));
  const key = new THREE.DirectionalLight("#fff1e0", 2.2);
  key.position.set(W + 5, 11, D + 7);
  key.target.position.copy(target);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.camera.left = -13;
  key.shadow.camera.right = 13;
  key.shadow.camera.top = 13;
  key.shadow.camera.bottom = -13;
  key.shadow.camera.far = 50;
  key.shadow.bias = -0.0004;
  key.shadow.normalBias = 0.02;
  key.shadow.radius = 5;
  scene.add(key, key.target);

  // textures (CC0, Poly Haven)
  const tl = new THREE.TextureLoader();
  const texSet = (name: string, rx: number, ry: number, rough = 1) => {
    const out: Record<string, THREE.Texture> = {};
    for (const k of ["diff", "nor", "rough"]) {
      const t = tl.load(`${A}tex/${name}_${k}.webp`);
      t.wrapS = t.wrapT = THREE.RepeatWrapping;
      t.repeat.set(rx, ry);
      t.anisotropy = 8;
      if (k === "diff") t.colorSpace = THREE.SRGBColorSpace;
      out[k] = t;
    }
    return new THREE.MeshStandardMaterial({ map: out.diff, normalMap: out.nor, roughnessMap: out.rough, roughness: rough });
  };

  // ---- the shell: floor, walls with a thick cut edge, a plinth
  const floorM = texSet("wood_floor", W / 2.4, D / 2.4, 0.5);
  floorM.color.set("#f3dcc4");
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(W, D), floorM);
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(W / 2, 0, D / 2);
  floor.receiveShadow = true;
  scene.add(floor);
  const T = 0.24; // wall thickness
  const BOOTH_X = 3.6, BOOTH_Z = 3.2, BRICK_X = 9.6;
  const plaster = P.plasterMaterial("#efe8dc", 3, 2);
  const foam = P.foamMaterial("#5a5c63", 6, 5);
  const brickM = texSet("brick_wall_10", (W - BRICK_X) / 1.6, H / 1.6);
  const wallPiece = (x0: number, x1: number, m: THREE.Material) => { // on the back wall (z = 0)
    const b = P.box(x1 - x0, H, T, m);
    b.position.set((x0 + x1) / 2, H / 2, -T / 2);
    scene.add(b);
  };
  const sidePiece = (z0: number, z1: number, m: THREE.Material) => { // on the left wall (x = 0)
    const b = P.box(T, H, z1 - z0, m);
    b.position.set(-T / 2, H / 2, (z0 + z1) / 2);
    scene.add(b);
  };
  wallPiece(-T, BOOTH_X, foam);
  wallPiece(BOOTH_X, BRICK_X, P.mat("#120d0a", 0.9));
  wallPiece(BRICK_X, W, brickM);
  sidePiece(0, BOOTH_Z, foam);
  sidePiece(BOOTH_Z, D, plaster);
  const slatWood = texSet("wood_floor", 0.12, 1.4, 0.55);
  slatWood.color.set("#e9b98a");
  scene.add(P.slatWall(BOOTH_X, BRICK_X, H, slatWood));
  // thick cream caps on the cut edge of the walls, and the plinth
  const capM = P.plasterMaterial("#f4efe6", 6, 1);
  const cap1 = P.box(W + T, 0.07, T + 0.02, capM);
  cap1.position.set(W / 2 - T / 2, H + 0.035, -T / 2);
  const cap2 = P.box(T + 0.02, 0.07, D + T, capM);
  cap2.position.set(-T / 2, H + 0.035, D / 2 - T / 2);
  const endCap1 = P.box(T + 0.02, H + 0.07, 0.02, capM);
  endCap1.position.set(-T / 2, (H + 0.07) / 2, D + 0.0);
  const endCap2 = P.box(0.02, H + 0.07, T + 0.02, capM);
  endCap2.position.set(W, (H + 0.07) / 2, -T / 2);
  const plinth = P.box(W + T + 0.3, 0.3, D + T + 0.3, P.mat("#e6dfd2", 0.85));
  plinth.position.set(W / 2 - T / 2, -0.15 - 0.001, D / 2 - T / 2);
  scene.add(cap1, cap2, endCap1, endCap2, plinth);
  const skirt = P.mat("#1c1410", 0.6);
  const sk1 = P.box(W - BOOTH_X, 0.09, 0.025, skirt);
  sk1.position.set((W + BOOTH_X) / 2, 0.045, 0.06);
  const sk2 = P.box(0.025, 0.09, D - BOOTH_Z, skirt);
  sk2.position.set(0.0125, 0.045, (D + BOOTH_Z) / 2);
  scene.add(sk1, sk2);
  // a soft shadow under the whole model
  const sh = document.createElement("canvas");
  sh.width = sh.height = 128;
  const shc = sh.getContext("2d")!;
  const gr = shc.createRadialGradient(64, 64, 10, 64, 64, 64);
  gr.addColorStop(0, "rgba(0,0,0,.5)");
  gr.addColorStop(1, "rgba(0,0,0,0)");
  shc.fillStyle = gr;
  shc.fillRect(0, 0, 128, 128);
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(W * 1.8, D * 1.8),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(sh), transparent: true, depthWrite: false }));
  ground.rotation.x = -Math.PI / 2;
  ground.position.set(W / 2 + 0.8, -0.31, D / 2 + 0.8);
  scene.add(ground);
  const shell = new Set<THREE.Object3D>(scene.children); // the shell is drawn for the final size and does not move

  // ---- the recording booth behind glass
  const g1 = P.glassWall(BOOTH_X, H);
  g1.position.set(0, 0, BOOTH_Z);
  const g2 = P.glassWall(BOOTH_Z - 0.95, H); // the booth door is the gap at its front end
  g2.position.set(BOOTH_X, 0, 0);
  g2.rotation.y = -Math.PI / 2;
  scene.add(g1, g2);
  const boothRug = P.rug(2.6, 2.3, "#6b6f78");
  boothRug.position.set(1.75, 0.007, 1.55);
  scene.add(boothRug);
  const kit = P.drumKit();
  kit.position.set(2.65, 0, 0.95);
  kit.rotation.y = Math.PI / 4;
  scene.add(kit);
  const mic = P.micStand();
  mic.position.set(1.8, 0, 2.7);
  mic.rotation.y = look(1.8, 2.7, 1.0, 1.9);
  scene.add(mic);
  scene.add(P.cable([[1.8, 0.01, 2.7], [2.4, 0.01, 2.95], [3.2, 0.01, 3.0], [3.55, 0.01, 2.6]]));

  // ---- the control room: console, monitors, racks, the big screen on the slat wall
  const consoleX = 6.68, consoleZ = 3.25;
  const desk = P.mixingConsole(32);
  desk.group.position.set(consoleX, 0, consoleZ);
  scene.add(put(P.rug(4.6, 3.4, "#5d6068"), consoleX, 0.007, consoleZ + 0.9));
  scene.add(desk.group);
  const faders = desk.faders;
  for (const [x, s] of [[4.95, 1], [8.4, -1]] as [number, number][]) {
    const sp = P.studioMonitor(true);
    sp.position.set(x, 0, 1.55);
    sp.rotation.y = look(x, 1.55, consoleX, 4.6);
    scene.add(sp);
    const rk = P.gearRack(6);
    rk.position.set(consoleX + s * -2.25, 0, consoleZ + 0.1);
    rk.rotation.y = s * 0.28;
    scene.add(rk);
  }
  const chair = P.officeChair();
  chair.position.set(4.95, 0, 4.55);
  chair.rotation.y = Math.PI - 0.5;
  scene.add(chair);
  scene.add(P.cable([[4.5, 0.01, 3.6], [5.0, 0.01, 3.95], [5.6, 0.01, 3.8]]));
  scene.add(P.cable([[8.9, 0.01, 3.6], [8.4, 0.01, 4.05], [7.8, 0.01, 3.8]]));
  // the big screen on the slat wall: how far the production is
  const wallScreen = new Screen("progress", 768, 432);
  const tvFrame = P.rbox(3.2, 1.86, 0.07, P.mat("#0b0c0f", 0.3, 0.6), 0.02);
  tvFrame.position.set(consoleX, 2.15, 0.13);
  const tv = new THREE.Mesh(new THREE.PlaneGeometry(3.1, 1.75), wallScreen.mat);
  tv.position.set(consoleX, 2.15, 0.17);
  scene.add(tvFrame, tv);
  const tvGlow: THREE.PointLight | null = new THREE.PointLight("#7aa2ff", 0, 4, 2);
  tvGlow.position.set(consoleX, 2.0, 0.8);
  scene.add(tvGlow);
  // guitars, an amp and a synth
  const gs = P.guitarStand([P.guitar("sunburst"), P.guitar("red")]);
  gs.position.set(4.2, 0, 0.6);
  gs.rotation.y = 0.35;
  scene.add(gs);
  const ampBox = P.amp();
  ampBox.position.set(3.95, 0, 1.45);
  ampBox.rotation.y = 0.9;
  scene.add(ampBox);
  scene.add(P.cableCoil(4.5, 1.6));
  const syn = P.synth();
  syn.position.set(9.2, 0, 2.1);
  syn.rotation.y = -0.55;
  scene.add(syn);

  // on-air sign
  const onairC = document.createElement("canvas");
  onairC.width = 256;
  onairC.height = 80;
  const onairT = new THREE.CanvasTexture(onairC);
  onairT.colorSpace = THREE.SRGBColorSpace;
  const onairM = new THREE.MeshStandardMaterial({ map: onairT, emissiveMap: onairT, emissive: "#ffffff", emissiveIntensity: 0.4 });
  const onair = P.rbox(0.9, 0.3, 0.06, P.mat("#111", 0.5), 0.02);
  onair.position.set(4.25, 2.85, 0.1);
  const onairFace = new THREE.Mesh(new THREE.PlaneGeometry(0.85, 0.26), onairM);
  onairFace.position.set(4.25, 2.85, 0.131);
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
    onairM.emissiveIntensity = live ? 1.6 : 0.25;
  };
  drawOnair(false);

  // ---- the brick corner: a window on the city at night, the reviewers' sofa, the Mac that renders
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
  winM.color.setScalar(1.1);
  const WX = 11.3, WY = 1.85;
  const win = new THREE.Mesh(new THREE.PlaneGeometry(2.1, 1.5), winM);
  win.position.set(WX, WY, 0.005);
  const frameM = P.mat("#151515", 0.4, 0.7);
  const fr = [P.box(2.24, 0.08, 0.1, frameM), P.box(2.24, 0.08, 0.1, frameM), P.box(0.08, 1.62, 0.1, frameM),
    P.box(0.08, 1.62, 0.1, frameM), P.box(0.04, 1.5, 0.06, frameM), P.box(2.1, 0.04, 0.06, frameM)];
  fr[0].position.set(WX, WY + 0.79, 0.04); fr[1].position.set(WX, WY - 0.79, 0.04);
  fr[2].position.set(WX - 1.1, WY, 0.04); fr[3].position.set(WX + 1.1, WY, 0.04);
  fr[4].position.set(WX, WY, 0.03); fr[5].position.set(WX, WY, 0.03);
  const sill = P.box(2.35, 0.05, 0.24, P.mat("#e8e1d4", 0.7));
  sill.position.set(WX, WY - 0.83, 0.1);
  scene.add(win, ...fr, sill);
  const moon = new THREE.PointLight("#9fb6ff", 1.0, 4, 1.5);
  moon.position.set(WX, WY, 0.7);
  scene.add(moon);
  // the Mac that renders: a tall rack in the corner, its LEDs blink while a take renders
  const rack = P.rbox(0.7, 2.0, 0.75, P.mat("#1a1d24", 0.35, 0.6), 0.02);
  rack.position.set(12.5, 1.0, 0.5);
  scene.add(rack);
  const leds: THREE.MeshStandardMaterial[] = [];
  for (let j = 0; j < 8; j++) {
    const slot = P.box(0.62, 0.18, 0.02, P.mat("#262b35", 0.4, 0.5));
    slot.position.set(12.5, 0.3 + j * 0.22, 0.88);
    const lm = new THREE.MeshStandardMaterial({ color: "#123", emissive: j % 2 ? "#25d0a5" : "#7aa2ff", emissiveIntensity: 0.1 });
    leds.push(lm);
    const led = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.012, 0.01), lm);
    led.position.set(12.35, 0.3 + j * 0.22, 0.895);
    scene.add(slot, led);
  }

  // ---- the left wall: the green-screen set, panels, the designer's mood board
  const green = P.mat("#1f9a50", 0.95);
  const gsW = 2.5, gsZ = 4.75;
  const gsWall = new THREE.Mesh(new THREE.PlaneGeometry(gsW, H - 0.5), green);
  gsWall.rotation.y = Math.PI / 2;
  gsWall.position.set(0.012, (H - 0.5) / 2 + 0.35, gsZ);
  const cove = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.35, gsW, 16, 1, true, Math.PI * 1.5, Math.PI / 2), green);
  cove.rotation.x = Math.PI / 2;
  cove.rotation.z = 0;
  cove.position.set(0.36, 0.35, gsZ);
  cove.material.side = THREE.DoubleSide;
  const gsFloor = new THREE.Mesh(new THREE.PlaneGeometry(1.6, gsW), green);
  gsFloor.rotation.x = -Math.PI / 2;
  gsFloor.position.set(0.35 + 0.8, 0.004, gsZ);
  gsFloor.receiveShadow = true;
  scene.add(gsWall, cove, gsFloor);
  const softbox = (x: number, z: number, ry: number, withLight: boolean) => {
    const g = new THREE.Group();
    g.add(put(P.cyl(0.018, 0.018, 1.7, P.M.satin, 8), 0, 0.85, 0));
    const sb = P.rbox(0.6, 0.6, 0.18, P.mat("#1a1a1a", 0.6), 0.02);
    sb.position.y = 1.8;
    const face = new THREE.Mesh(new THREE.PlaneGeometry(0.54, 0.54),
      new THREE.MeshStandardMaterial({ color: "#fff", emissive: "#fff4dc", emissiveIntensity: 1.6 }));
    face.position.set(0, 1.8, 0.091);
    for (const a of [0, 2.1, 4.2]) {
      const leg = P.box(0.025, 0.025, 0.45, P.M.satin);
      leg.position.set(Math.sin(a) * 0.18, 0.02, Math.cos(a) * 0.18);
      leg.rotation.y = a;
      g.add(leg);
    }
    g.add(sb, face);
    g.position.set(x, 0, z);
    g.rotation.y = ry;
    scene.add(g);
    if (withLight) {
      const l = new THREE.PointLight("#fff1d6", 2.4, 4.5, 1.6);
      l.position.set(x - 0.3, 1.7, z);
      scene.add(l);
    }
  };
  softbox(1.9, 3.6, look(1.9, 3.6, 0.4, gsZ), true);
  softbox(1.9, 5.85, look(1.9, 5.85, 0.4, gsZ), false);
  // tripod and camera aimed at the set
  const tripod = new THREE.Group();
  for (const a of [0, 2.1, 4.2]) {
    const leg = P.box(0.025, 1.35, 0.025, P.mat("#1b1b1b", 0.4, 0.6));
    leg.position.set(Math.sin(a) * 0.22, 0.65, Math.cos(a) * 0.22);
    leg.rotation.set(Math.cos(a) * 0.3, 0, -Math.sin(a) * 0.3);
    tripod.add(leg);
  }
  tripod.add(put(P.box(0.14, 0.08, 0.14, P.mat("#222", 0.4, 0.6)), 0, 1.32, 0));
  tripod.position.set(2.75, 0, 5.0);
  scene.add(tripod);
  const recM = new THREE.MeshStandardMaterial({ color: "#300", emissive: "#ff2a2a", emissiveIntensity: 0 });
  // acoustic panels: red and charcoal fabric, a cluster of hexagons
  const onLeft = (o: THREE.Object3D, z: number, y: number) => { o.rotation.y = Math.PI / 2; o.position.set(0.0, y, z); scene.add(o); };
  onLeft(P.fabricPanel(0.6, 1.4, "#9e1b22"), 7.3, 1.75);
  onLeft(P.fabricPanel(0.6, 1.4, "#9e1b22"), 9.6, 1.75);
  
  const hexC = [[0, 0], [0.33, 0.0], [0.165, 0.29], [0.495, 0.29], [-0.165, 0.29], [0.165, -0.29]];
  hexC.forEach(([dz, dy], i) => onLeft(P.hexPanel(0.18, i % 3 === 1 ? "#9e1b22" : "#3a3c42"), 8.35 + dz, 2.75 + dy));
  // two red panels on the brick, either side of the window
  for (const x of [9.95, 12.65]) {
    const pnl = P.fabricPanel(0.5, 1.3, "#9e1b22");
    pnl.position.set(x, 1.8, 0);
    scene.add(pnl);
  }
  // the designer's mood board
  const mb = document.createElement("canvas");
  mb.width = 512;
  mb.height = 320;
  const mc = mb.getContext("2d")!;
  mc.fillStyle = "#1c1d21";
  mc.fillRect(0, 0, 512, 320);
  const mcol = ["#e8833a", "#4a90d9", "#9b59b6", "#25d0a5", "#f0c419", "#d9534f", "#a67c52", "#ccd"];
  for (let i = 0; i < 8; i++) {
    const gx = 14 + (i % 4) * 124, gy = 14 + Math.floor(i / 4) * 150;
    const gg = mc.createLinearGradient(gx, gy, gx + 110, gy + 140);
    gg.addColorStop(0, mcol[i]);
    gg.addColorStop(1, "#111");
    mc.fillStyle = gg;
    mc.fillRect(gx, gy, 110, 140);
  }
  const mbt = new THREE.CanvasTexture(mb);
  mbt.colorSpace = THREE.SRGBColorSpace;
  const mboard = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 0.94), new THREE.MeshStandardMaterial({ map: mbt, roughness: 0.6 }));
  mboard.rotation.y = Math.PI / 2;
  mboard.position.set(0.02, 1.65, 8.45);
  scene.add(mboard);

  // ---- rugs and cables around the room
  const tableRug = P.rug(2.9, 2.5, "#8a6a55", "#3a2a22");
  tableRug.position.set(7.4, 0.007, 8.05);
  scene.add(tableRug);

  // ---- lights: track lights wash the walls, Edison bulbs over the console and the edit bay
  const back = (x: number) => P.trackLight(scene, new THREE.Vector3(x, H - 0.08, 0.5), new THREE.Vector3(x, 1.0, 0.05));
  const left = (z: number) => P.trackLight(scene, new THREE.Vector3(0.5, H - 0.08, z), new THREE.Vector3(0.05, 1.0, z));
  [0.9, 2.6, 4.25, 9.1, 10.2, 12.4].forEach(back);
  [7.3, 9.6].forEach(left);
  for (const x of [5.85, 6.68, 7.5]) P.edisonBulb(scene, x, 3.85, H, 0.95, 4);
  for (const z of [5.0, 6.7, 8.4]) P.edisonBulb(scene, 12.0, z, H, 1.05, 3);
  P.edisonBulb(scene, 1.7, 1.5, H, 0.9, 3.5); // inside the booth

  // ---- the rooms: glass partitions with a solid lower part, doorways, lit signs; a floor finish per room
  const buildRooms = () => {
    const wallM = P.plasterMaterial("#ece4d6", 2, 1);
    const CZ = 6.3; // front wall of the control room and the film room
    const RX = 11.0; // left wall of the lounge and the edit room
    const LZ = 3.7; // front wall of the lounge
    const along = (o: THREE.Object3D, x: number, z: number, ry = 0) => { o.position.set(x, 0, z); o.rotation.y = ry; scene.add(o); return o; };
    along(P.partition(BOOTH_X, wallM, [[2.4, 3.4]]), 0, CZ); // film room front
    along(P.partition(9.8 - BOOTH_X, wallM, [[5.0, 5.9]]), BOOTH_X, CZ); // control room front
    along(P.partition(CZ - BOOTH_Z, wallM), BOOTH_X, CZ, Math.PI / 2); // between the film room and the control room
    along(P.partition(CZ, wallM, [[3.9, 4.9]]), 9.8, CZ, Math.PI / 2); // control room right
    along(P.partition(W - RX, wallM, [[0.3, 1.2]]), RX, LZ); // lounge front
    along(P.partition(LZ, wallM, [], 2.7), RX, LZ, Math.PI / 2); // lounge left
    along(P.partition(D - LZ, wallM, [[2.7, 3.7]]), RX, D, Math.PI / 2); // edit room left
    const sign = (text: string, x: number, z: number, ry = 0) => { const s0 = P.roomSign(text); s0.position.set(x, 2.95, z); s0.rotation.y = ry; scene.add(s0); };
    sign("אולפן צילום", 2.9, CZ + 0.08);
    sign("חדר בקרה", 4.05, CZ + 0.08);
    sign("חדר הקלטה", 1.8, BOOTH_Z + 0.06);
    sign("טרקלין", RX + 0.75, LZ + 0.08);
    sign("חדר עריכה", RX + 0.08, D - 3.2, Math.PI / 2);
    // floor finishes: polished concrete in the film room, carpet in the edit room
    const conc = new THREE.Mesh(new THREE.PlaneGeometry(BOOTH_X - 0.05, CZ - BOOTH_Z - 0.05), P.mat("#8d8a86", 0.55, 0.1));
    conc.rotation.x = -Math.PI / 2;
    conc.position.set(BOOTH_X / 2, 0.003, (CZ + BOOTH_Z) / 2);
    conc.receiveShadow = true;
    scene.add(conc);
    scene.add(put(P.rug(W - RX - 0.3, D - LZ - 0.5, "#555b66", "#33363d"), (W + RX) / 2, 0.006, (D + LZ) / 2));
  };

  // furniture loaded from the CC0 models
  const loader = new GLTFLoader();
  const models: Record<string, THREE.Object3D> = {};
  const want = ["metal_office_desk", "vintage_video_camera", "standing_chalkboard_01", "potted_plant_02",
    "wall_clock", "desk_lamp_arm_01", "classic_laptop", "clipboard", "filmstrip_projector_8mm",
    "hanging_industrial_lamp", "sofa_02", "round_wooden_table_01"];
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
  const addScreen = (lane: string, kind: Kind, x: number, z: number, ry: number, y = 0.79, w = 0.62, h = 0.38) => {
    const s = new Screen(kind, kind === "daw" || kind === "timeline" ? 320 : 256, kind === "daw" || kind === "timeline" ? 180 : 150);
    const m = monitor(s, w, h);
    m.position.set(x, y, z);
    m.rotation.y = ry;
    scene.add(shadows(m));
    (screens[lane] = screens[lane] || []).push(s);
    return s;
  };
  // the console's three displays
  const scrY = desk.screenY - 0.28, scrZ = consoleZ + desk.screenZ;
  addScreen("film_editor", "timeline", consoleX - 0.86, scrZ + 0.06, 0.22, scrY, 0.8, 0.46);
  addScreen("sound_editor", "daw", consoleX, scrZ, 0, scrY, 0.86, 0.48);
  addScreen("producer", "board", consoleX + 0.86, scrZ + 0.06, -0.22, scrY, 0.8, 0.46);

  const ready = Promise.all([
    ...want.map((n) => loader.loadAsync(`${A}${n}.glb`).then((g) => { models[n] = g.scene; }).catch(() => {})),
    loader.loadAsync(`${A}RobotExpressive.glb`),
  ]).then((res) => {
    const robotG: any = res[res.length - 1];
    // the designer's desk against the left wall
    place("metal_office_desk", 0.5, 0, 8.6, Math.PI / 2, [0.6, 1, 0.7]);
    addScreen("visual", "grid", 0.45, 8.6, Math.PI / 2, 0.79, 0.7, 0.42);
    place("desk_lamp_arm_01", 0.45, 0.79, 9.15, Math.PI / 2 + 0.6, 1);
    // the director's storyboard
    place("standing_chalkboard_01", 4.3, 0, 6.75, 0.85, 1.15);
    // the camera on the tripod
    const cam = place("vintage_video_camera", 2.75, 1.36, 5.0, -Math.PI / 2, 3.4);
    if (cam) {
      const rec = new THREE.Mesh(new THREE.SphereGeometry(0.025, 10, 8), recM);
      rec.position.set(2.75, 1.78, 5.18);
      scene.add(rec);
    }
    // the writers' round table with their laptops
    const table = place("round_wooden_table_01", 7.4, 0, 8.0, 0, 1.0);
    const top = table ? new THREE.Box3().setFromObject(table).max.y : 0.75;
    for (const lane of ["preprod", "writer", "prompt_engineer"]) {
      const st = STATIONS.find((s) => s.lane === lane)!;
      const dx = st.at[0] - 7.4, dz = st.at[1] - 8.0, dl = Math.hypot(dx, dz);
      const lx = 7.4 + (dx / dl) * 0.28, lz = 8.0 + (dz / dl) * 0.28;
      const ry = Math.atan2(dx, dz);
      addScreen(lane, "script", lx, lz, ry, top - 0.22, 0.42, 0.26).mat.side = THREE.DoubleSide;
    }
    place("clipboard", 7.55, top, 7.75, 0.4, 1.2);
    for (const [dx, dz, drop] of [[-0.25, 0, 1.15], [0.2, 0.18, 1.3], [0.1, -0.25, 1.05]]) P.edisonBulb(scene, 7.4 + dx, 8.0 + dz, H, drop, 2.6);
    // the edit bay along the right side
    for (const [lane, kind, z] of [["video_analyst", "graph", 5.0], ["qc", "check", 6.7], ["delivery", "film", 8.4]] as [string, Kind, number][]) {
      place("metal_office_desk", 11.75, 0, z, Math.PI / 2, [0.75, 1, 0.75]);
      addScreen(lane, kind, 11.6, z - 0.22, Math.PI / 2, 0.79, 0.62, 0.38);
      addScreen(lane, kind, 11.6, z + 0.42, Math.PI / 2 + 0.25, 0.79, 0.5, 0.32);
    }
    place("filmstrip_projector_8mm", 11.7, 0.79, 8.95, 1.4, 1.3);
    place("clipboard", 11.8, 0.79, 6.35, 2.2, 1.2);
    // the reviewers' corner under the window
    place("sofa_02", WX, 0, 0.85, 0, 1.05);
    const ct = P.rbox(1.0, 0.4, 0.55, P.mat("#3a2a20", 0.45), 0.03);
    ct.position.set(WX, 0.2, 1.85);
    scene.add(ct);
    place("classic_laptop", WX - 0.15, 0.4, 1.85, 0.3, 0.7);
    scene.add(put(P.rug(2.6, 1.9, "#7a7f88"), WX, 0.007, 1.5));
    place("potted_plant_02", 12.55, 0, 2.3, 0.4, 1.15);
    place("potted_plant_02", 4.0, 0, 3.7, 2.0, 0.95);
    place("potted_plant_02", 0.45, 0, 7.0, 1.0, 0.95);
    place("wall_clock", 9.95, 2.95, 0.03, 0, 0.9);

    // move the right-hand rooms and the front rooms out (see SX/SZ), then build the walls between the rooms
    for (const o of [...scene.children]) {
      if (shell.has(o)) continue;
      o.position.x = sx(o.position.x);
      o.position.z = sz(o.position.z);
    }
    buildRooms();

    // the robots, one per agent: pearl white with the agent's colour
    const pearl = new THREE.Color("#f2f0ec");
    // smooth the low-poly robot once (shared by every clone): weld the vertices and recompute the normals
    robotG.scene.traverse((c: any) => {
      if (c.isMesh && !c.userData.smooth) {
        const g0 = c.geometry.clone();
        g0.deleteAttribute("normal");
        const g1 = mergeVertices(g0, 1e-4);
        g1.computeVertexNormals();
        c.geometry = g1;
        c.userData.smooth = true;
      }
    });
    for (const st of STATIONS) {
      const root = SkeletonUtils.clone(robotG.scene);
      root.scale.setScalar(0.3);
      root.position.set(st.at[0], 0, st.at[1]);
      root.rotation.y = st.face;
      const tint = pearl.clone().lerp(new THREE.Color(st.tint), 0.62);
      root.traverse((c: any) => {
        if (c.isMesh) {
          c.castShadow = true;
          c.receiveShadow = true;
          const ms = Array.isArray(c.material) ? c.material : [c.material];
          c.material = ms.map((m: any) => {
            const main = /main/i.test(m.name);
            const n = new THREE.MeshPhysicalMaterial({
              color: main ? tint : m.color, roughness: main ? 0.28 : 0.4,
              metalness: /grey|gray/i.test(m.name) ? 0.7 : 0.1, clearcoat: 0.8, clearcoatRoughness: 0.18,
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
      // the "file" it hands over: a small glowing card in the agent's colour, held in front of it
      const carry = new THREE.Group();
      const card = new THREE.Mesh(new THREE.BoxGeometry(1.0, 0.7, 0.12),
        new THREE.MeshStandardMaterial({ color: st.tint, emissive: st.tint, emissiveIntensity: 2.2, roughness: 0.3 }));
      carry.add(card);
      carry.position.set(0, 3.5, 1.35);
      carry.visible = false;
      root.add(carry);
      const r: Robot = { st, root, mixer, actions, state: "", tag, bubble, badge, pos: root.position.clone(), leg: 0,
        moving: false, screens: screens[st.lane] || [], wrap, lab,
        plan: "", steps: [], idx: 0, loopPlan: false, path: [], arrived: true, holdUntil: 0, carry, idleSince: 0, yaw: st.face };
      mixer.addEventListener("finished", () => {
        const cur = r.steps[r.idx];
        if (r.once && cur?.once && r.arrived) advance(r);
        else if (r.once) play(r, "Idle");
      });
      play(r, "Idle");
      robots.push(r);
    }
  });

  // ---- the robots' plans: walk (through the doors) to each step's place, face, act; then the next step
  // the room's own clock: it runs with the frames drawn (and frame by frame while a recording is made)
  let simT = 0;
  const tnow = () => simT;
  const startStep = (r: Robot) => {
    const s = r.steps[r.idx];
    if (!s) return;
    r.path = route([r.root.position.x, r.root.position.z], s.at);
    r.arrived = false;
    r.carry.visible = !!s.carry;
  };
  const advance = (r: Robot) => {
    if (r.idx + 1 < r.steps.length) r.idx++;
    else if (r.loopPlan) r.idx = 0;
    else return;
    startStep(r);
  };
  const setPlan = (r: Robot, key: string, steps: Step[], loopPlan = false) => {
    if (r.plan === key) return;
    r.plan = key;
    if (key === "home" || /^(done|fail):/.test(key)) r.idleSince = tnow();
    r.steps = steps;
    r.idx = 0;
    r.loopPlan = loopPlan;
    startStep(r);
  };
  const arrive = (r: Robot) => {
    const s = r.steps[r.idx];
    r.arrived = true;
    r.moving = false;
    if (!s) { play(r, "Idle"); return; }
    if (s.face !== undefined) r.yaw = s.face;
    play(r, s.anim, !!s.once);
    r.holdUntil = s.hold ? tnow() + s.hold : 0;
  };
  const home = (r: Robot) => ({ at: r.st.at as P2, face: r.st.face });
  const near = (from: P2, to: P2, gap = 0.75): P2 => {
    const dx = from[0] - to[0], dz = from[1] - to[1], l = Math.hypot(dx, dz) || 1;
    return [to[0] + (dx / l) * gap, to[1] + (dz / l) * gap];
  };
  const faceTo = (a: P2, b: P2) => Math.atan2(b[0] - a[0], b[1] - a[1]);
  const byLane = (lane: string) => robots.find((x) => x.st.lane === lane);

  // confetti when the film is ready
  const confN = 420;
  const confP = new Float32Array(confN * 3), confV = new Float32Array(confN * 3), confC = new Float32Array(confN * 3);
  const confG = new THREE.BufferGeometry();
  confG.setAttribute("position", new THREE.BufferAttribute(confP, 3));
  confG.setAttribute("color", new THREE.BufferAttribute(confC, 3));
  const conf = new THREE.Points(confG, new THREE.PointsMaterial({ size: 0.07, vertexColors: true, transparent: true, opacity: 0.95 }));
  conf.visible = false;
  scene.add(conf);
  let confUntil = 0;
  const confetti = (cx: number, cz: number) => {
    const pal = ["#ff5a5f", "#ffd23f", "#3ec300", "#2ab7ca", "#c58cff", "#ff8c42", "#ffffff"].map((c) => new THREE.Color(c));
    for (let i = 0; i < confN; i++) {
      confP.set([cx + (Math.random() - 0.5) * 2.4, 2.6 + Math.random() * 0.8, cz + (Math.random() - 0.5) * 2.4], i * 3);
      confV.set([(Math.random() - 0.5) * 0.8, Math.random() * 1.2, (Math.random() - 0.5) * 0.8], i * 3);
      const c = pal[i % pal.length];
      confC.set([c.r, c.g, c.b], i * 3);
    }
    confG.attributes.position.needsUpdate = true;
    confG.attributes.color.needsUpdate = true;
    conf.visible = true;
    confUntil = tnow() + 9;
  };
  const PARTY: P2 = [2.9, 9.55];
  let partyUntil = 0;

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

  // without a real GPU (software rendering) the room runs light: no ambient occlusion, ~8 frames a second,
  // so it never slows the page down; localStorage studio.room.hq = "1" forces full quality
  const gl = renderer.getContext();
  const dbg = gl.getExtension("WEBGL_debug_renderer_info");
  const gpu = dbg ? String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL)) : "";
  const soft = /swiftshader|llvmpipe|softpipe|software/i.test(gpu) && localStorage.getItem("studio.room.hq") !== "1";
  if (soft) renderer.setPixelRatio(1);
  const hi = !soft && Math.min(window.innerWidth, host.clientWidth || 800) > 700 && localStorage.getItem("studio.room.ao") !== "0";
  const composer = new EffectComposer(renderer, new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 0 }));
  composer.addPass(new RenderPass(scene, camera));
  let gtao: GTAOPass | null = null;
  if (hi) {
    gtao = new GTAOPass(scene, camera, 800, 500);
    gtao.blendIntensity = 0.85;
    gtao.updateGtaoMaterial({ radius: 0.35, distanceExponent: 1.6, thickness: 1.0, scale: 1.0, samples: 16 });
    composer.addPass(gtao);
  }
  // the glow starts well above the white walls (only lamps, screens and LEDs bloom): with a lower threshold
  // the whole room bloomed white wherever ambient occlusion is off or weak (phones, some GPUs)
  const bloom = new UnrealBloomPass(new THREE.Vector2(800, 500), hi ? 0.4 : 0.3, 0.45, hi ? 1.35 : 1.6);
  composer.addPass(bloom);
  composer.addPass(new OutputPass());
  const grade = new ShaderPass({
    uniforms: { tDiffuse: { value: null } },
    vertexShader: "varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.0); }",
    fragmentShader: `uniform sampler2D tDiffuse; varying vec2 vUv;
      void main(){ vec4 c = texture2D(tDiffuse, vUv);
        vec3 col = c.rgb; float l = dot(col, vec3(0.299,0.587,0.114));
        col = mix(vec3(l), col, 1.12);                       // a little more colour
        col = (col - 0.5) * 1.06 + 0.5;                       // a little more contrast
        col *= vec3(1.03, 1.0, 0.96);                         // warm
        vec2 d = vUv - 0.5; col *= 1.0 - dot(d, d) * 0.55;    // vignette
        gl_FragColor = vec4(col, c.a); }`,
  });
  composer.addPass(grade);
  const smaa = new SMAAPass(800, 500);
  composer.addPass(smaa);

  let touched = false;
  let fixedSize: [number, number] | null = null; // a recording is made at a fixed size
  const size = () => {
    const w = fixedSize ? fixedSize[0] : host.clientWidth || 800;
    const h = fixedSize ? fixedSize[1] : Math.max(320, Math.min(640, Math.round(w * 0.62)));
    renderer.setSize(w, h);
    composer.setPixelRatio(renderer.getPixelRatio());
    composer.setSize(w, h);
    labels.setSize(w, h);
    // keep the whole room in the frame: step back until it fits the width and the height
    camera.aspect = w / h;
    const tv = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    camDist = Math.max(9.6 / (tv * camera.aspect), 7.0 / tv);
    if (!touched) camera.position.copy(controls.target).addScaledVector(camDir, camDist);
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
  controls.addEventListener("start", () => { touched = true; });
  const baseAz = controls.getAzimuthalAngle();
  let lastDraw = 0;
  // one small step along the way (at most 5 cm), keeping a little distance from the others
  const walkStep = (r: Robot, dt: number) => {
    const [gx, gz] = r.path[0];
    const dx = gx - r.root.position.x, dz = gz - r.root.position.z;
    const d = Math.hypot(dx, dz);
    if (d < 0.06) {
      r.path.shift();
      if (!r.path.length) arrive(r);
      return;
    }
    const sp = r.steps[r.idx]?.carry ? 1.25 : 1.05;
    const stp = Math.min(d, dt * sp);
    r.root.position.x += (dx / d) * stp;
    r.root.position.z += (dz / d) * stp;
    r.yaw = Math.atan2(dx, dz);
    if (!r.moving) { play(r, "Walking"); r.moving = true; }
    for (const o of robots) {
      if (o === r) continue;
      const ox = r.root.position.x - o.root.position.x, oz = r.root.position.z - o.root.position.z;
      const od = Math.hypot(ox, oz);
      if (od > 0.001 && od < 0.55) { r.root.position.x += (ox / od) * (0.55 - od) * 0.15; r.root.position.z += (oz / od) * (0.55 - od) * 0.15; }
    }
  };
  let paused = false;    // the recordings are shown: the room draws nothing (the graphics card stays free)
  let recording = false; // a recording is being made: frames are made one by one by __rec, not by the screen
  // one step of the room's life: robots, confetti, screens, lights
  const step = (realDt: number) => {
    simT += realDt;
    const now = simT;
    if (!touched) {
      const k = recording ? 1 : Math.min(1, now / 3.2);
      const e = 1 - Math.pow(1 - k, 3);
      camera.zoom = 0.95 + 0.25 * e;
      camera.updateProjectionMatrix();
      const az = baseAz - 0.45 * (1 - e) + (recording ? 0 : Math.sin(now / 9) * 0.07 * e);
      const rad = camera.position.clone().sub(controls.target);
      const r = Math.hypot(rad.x, rad.z);
      camera.position.set(controls.target.x + Math.sin(az) * r, camera.position.y, controls.target.z + Math.cos(az) * r);
      camera.lookAt(controls.target);
    }
    const tn = now;
    for (const r of robots) {
      // walk the way to the current step; on arrival face and act; a held step moves on when its time is up
      for (let left = realDt; left > 1e-4 && r.path.length; left -= 0.05) walkStep(r, Math.min(0.05, left));
      if (!r.path.length && r.arrived && r.holdUntil && tn > r.holdUntil) {
        r.holdUntil = 0;
        advance(r);
      }
      // turn smoothly towards where it goes or what it faces
      let dy = r.yaw - r.root.rotation.y;
      dy = Math.atan2(Math.sin(dy), Math.cos(dy));
      r.root.rotation.y += dy * Math.min(1, realDt * 7);
      if (r.carry.visible) r.carry.position.y = 3.5 + Math.sin(tn * 6) * 0.08;
      r.mixer.update(realDt);
    }
    if (conf.visible) {
      const pa = confG.attributes.position as THREE.BufferAttribute;
      for (let i = 0; i < confN; i++) {
        confV[i * 3 + 1] -= realDt * 1.4;
        const vy = Math.max(confV[i * 3 + 1], -0.9);
        confP[i * 3] += (confV[i * 3] + Math.sin(tn * 3 + i) * 0.3) * realDt;
        confP[i * 3 + 1] = Math.max(0.02, confP[i * 3 + 1] + vy * realDt);
        confP[i * 3 + 2] += confV[i * 3 + 2] * realDt;
      }
      pa.needsUpdate = true;
      if (tn > confUntil) conf.visible = false;
    }
    if (now - screenT > 0.25 || now < screenT) {
      screenT = now;
      for (const list of Object.values(screens)) for (const s of list) if (s.on) { s.t = now; s.draw(); }
      for (let i = 0; i < leds.length; i++) leds[i].emissiveIntensity = live ? (Math.sin(now * 9 + i * 1.7) > 0 ? 3 : 0.2) : 0.1;
      recM.emissiveIntensity = live && robots.find((r) => r.st.lane === "video_operator")?.state === "busy" ? (Math.sin(now * 6) > 0 ? 4 : 0.5) : 0;
      if (live) faders.forEach((f, k) => { f.position.z = f.userData.z0 + Math.sin(now * 2 + k) * 0.03; });
      desk.drawMeters(now, live);
    }
  };
  const draw = (dt: number) => {
    if (touched) controls.update();
    composer.render(dt);
    labels.render(scene, camera);
  };
  const loop = () => {
    raf = requestAnimationFrame(loop);
    if (paused || recording || !visible || document.hidden) { clock.getDelta(); return; }
    if (soft && performance.now() - lastDraw < 120) return;
    lastDraw = performance.now();
    // the robots walk on real time: a slow frame moves them further in small steps, so on a slow machine
    // they still reach their places on time (and never jump through a wall)
    const realDt = Math.min(1.0, clock.getDelta());
    step(realDt);
    draw(Math.min(soft ? 0.15 : 0.05, realDt));
  };
  loop();
  renderer.domElement.addEventListener("webglcontextlost", () => console.warn("studio room: WebGL context lost"));
  // for the automated checks only: where each robot is and what it does
  if (localStorage.getItem("studio.room.debug") === "1") {
    (window as any).__room = () => robots.map((r) => ({ lane: r.st.lane, x: +r.root.position.x.toFixed(2), z: +r.root.position.z.toFixed(2),
      plan: r.plan, step: r.idx, walking: r.path.length > 0, carry: r.carry.visible, state: r.state, party: tnow() < partyUntil }));
  }

  // the data: who works now, what is on the wall
  let lastState = "";
  const seen = new Set<string>();
  let nextBreak = 25; // the first coffee break, seconds after the room opens
  let primed = false; // the first poll only records what already runs (no hand-offs for old work)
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
    // in a recording the wall shows the studio's sign: the real percent is drawn over the video
    if (recording) wallScreen.draw({ pct: 0, line: p.state === "done" ? "הסרט מוכן" : live ? "בהפקה" : "האולפן פנוי", state: "none" });
    else wallScreen.draw({ pct, line, state: p.state });
    if (tvGlow) tvGlow.intensity = live ? 2.2 : 0.6;
    const tn = tnow();
    // the film is ready: everybody meets in the creative space, dances, confetti; then back to work places
    if (p.state === "done" && lastState && lastState !== "done" && robots.length) {
      partyUntil = tn + 30; // the far ones need ~15 s to walk over
      confetti(PARTY[0], PARTY[1]);
      robots.forEach((r, i) => {
        const a = (i / robots.length) * Math.PI * 2;
        const at: P2 = [PARTY[0] + Math.sin(a) * 1.35, PARTY[1] + Math.cos(a) * 1.35];
        setPlan(r, "party", [{ at, face: faceTo(at, PARTY), anim: "Dance", hold: 12 }, { ...home(r), anim: "Idle" }]);
      });
    }
    lastState = p.state;
    // hand-offs: when an agent starts, the one who just finished brings it the result (a glowing card)
    for (const it of items) {
      if (it.status !== "running" || seen.has(it.id)) continue;
      seen.add(it.id);
      if (!primed || tn < partyUntil) continue;
      const prev = items.filter((x) => x.lane !== it.lane && x.status === "done" && x.end && x.kind !== "turn_wait"
        && (d.now || 0) - x.end < 25).sort((a, b) => b.end - a.end)[0];
      const from = prev && byLane(prev.lane), to = byLane(it.lane);
      if (!from || !to || from.state === "busy" || from.plan.startsWith("courier:")) continue;
      const fp: P2 = [from.root.position.x, from.root.position.z];
      const goal = to.steps.length ? to.steps[to.steps.length - 1].at : (to.st.at as P2);
      const spot = near(fp, goal, 0.8);
      setPlan(from, "courier:" + it.id, [
        { at: spot, face: faceTo(spot, goal), anim: "ThumbsUp", once: true, carry: true },
        { ...home(from), anim: "Idle" },
      ]);
    }
    primed = true;
    for (const r of robots) {
      const lane = r.st.lane;
      const mine = items.filter((i) => i.lane === lane);
      const cur = mine.filter((i) => i.status === "running").sort((a, b) => b.start - a.start)[0];
      const last = mine.sort((a, b) => (b.end || b.start) - (a.end || a.start))[0];
      const st = cur || info[lane]?.busy ? "busy" : last?.status === "failed" ? "failed" : info[lane]?.queued ? "queued" : last ? "done" : "idle";
      const was = r.state;
      r.state = st;
      if (tn < partyUntil) {
        // the film is ready: everyone is at the party
      } else if (r.plan.startsWith("courier:") && (r.idx < r.steps.length - 1 || !r.arrived) && st !== "busy") {
        // still carrying a file to a colleague
      } else if (cur) {
        const special = workSteps(lane, cur, home(r));
        if (lane === "director" && r.st.walk && !special) {
          // the director paces in front of the storyboard
          setPlan(r, "work:" + cur.id, r.st.walk.map((w) => ({ at: w, face: r.st.face, anim: "Yes", hold: 2.5 })), true);
        } else {
          setPlan(r, "work:" + cur.id, special || [{ ...home(r), anim: "Wave", once: true }, { ...home(r), anim: "Yes" }]);
        }
      } else if (r.plan.startsWith("break:") && (r.idx < r.steps.length - 1 || !r.arrived)) {
        // on a coffee break: back to the desk when it is over (or as soon as work comes)
      } else if (lane === "producer" && live) {
        // the producer goes round the studio: to whoever started work last (a failure first)
        const failedLane = items.filter((i) => i.status === "failed" && i.lane !== "producer").sort((a, b) => (b.end || 0) - (a.end || 0))[0]?.lane;
        const busyLane = items.filter((i) => i.status === "running" && i.lane !== "producer").sort((a, b) => b.start - a.start)[0]?.lane;
        const visit = failedLane || busyLane;
        const o = visit && byLane(visit);
        if (o) {
          const op: P2 = [o.root.position.x, o.root.position.z];
          const spot = near(home(r).at, op, 0.85);
          setPlan(r, "visit:" + visit, [{ at: spot, face: faceTo(spot, op), anim: failedLane ? "No" : "Yes", hold: 7 }, { ...home(r), anim: "Idle", hold: 8 }]);
        } else setPlan(r, "home", [{ ...home(r), anim: "Idle" }]);
      } else if (st === "failed") {
        setPlan(r, "fail:" + (last?.id || ""), [{ ...home(r), anim: "No", once: true }, { ...home(r), anim: "Idle" }]);
      } else if (st === "done" && was === "busy") {
        setPlan(r, "done:" + (last?.id || ""), [{ ...home(r), anim: "ThumbsUp", once: true }, { ...home(r), anim: "Idle" }]);
      } else if (!/^(done|fail):/.test(r.plan)) {
        setPlan(r, "home", [{ ...home(r), anim: "Idle" }]);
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
    // coffee breaks: now and then two agents with nothing to do meet in a corner and talk, then go back
    if (tn > nextBreak && tn >= partyUntil) {
      nextBreak = tn + 18 + Math.random() * 22;
      const free = robots.filter((r) => (r.plan === "home" || /^(done|fail):/.test(r.plan)) && r.arrived && !r.path.length
        && ["idle", "done"].includes(r.state) && !(live && r.st.lane === "producer") && tn - r.idleSince > 20);
      const used = new Set(robots.filter((r) => r.plan.startsWith("break:")).map((r) => r.plan.split(":")[1]));
      const corners = BREAKS.map((b, i) => ({ b, i })).filter(({ i }) => !used.has(String(i)));
      if (free.length >= 2 && corners.length) {
        // a corner near two free agents (with a little chance, so it is not always the same pair)
        const dist = (r: Robot, at: P2) => Math.hypot(r.root.position.x - at[0], r.root.position.z - at[1]);
        const options = corners.map(({ b, i }) => {
          const two = [...free].sort((x, y) => dist(x, b[0].at) - dist(y, b[0].at)).slice(0, 2);
          return { b, i, two, cost: dist(two[0], b[0].at) + dist(two[1], b[1].at) + Math.random() * 4 };
        }).sort((x, y) => x.cost - y.cost);
        const { b, i, two: [a, c] } = options[0];
        setPlan(a, `break:${i}:a`, [{ ...b[0], anim: "Wave", once: true }, { ...b[0], anim: "Yes", hold: 7 }, { ...b[0], anim: "Idle", hold: 4 }, { ...home(a), anim: "Idle" }]);
        setPlan(c, `break:${i}:b`, [{ ...b[1], anim: "Idle", hold: 3.5 }, { ...b[1], anim: "Yes", hold: 6 }, { ...b[1], anim: "ThumbsUp", once: true }, { ...home(c), anim: "Idle" }]);
      }
    }
    tags();
  };

  const dispose = () => {
    cancelAnimationFrame(raf);
    ro.disconnect();
    io.disconnect();
    controls.dispose();
    composer.dispose();
    pmrem.dispose();
    renderer.dispose();
    renderer.forceContextLoss(); // give the WebGL context back at once (a browser keeps only ~16)
    host.innerHTML = "";
  };
  // making the recordings (tools/record_room.js): the page drives the room frame by frame at a fixed size
  if (localStorage.getItem("studio.room.record") === "1") {
    (window as any).__rec = {
      start: (w: number, h: number) => { recording = true; touched = false; fixedSize = [w, h]; renderer.setPixelRatio(1); size(); },
      update: (d: any) => update(d, null),
      demo: (t: number) => demoActivity(t, "rec", NAMES),
      sim: (seconds: number, fps: number) => { for (let i = 0; i < Math.round(seconds * fps); i++) step(1 / fps); },
      frame: (fps: number, q = 0.9) => { step(1 / fps); draw(1 / fps); return renderer.domElement.toDataURL("image/jpeg", q); },
    };
  }
  // the recordings are on: stop drawing (and start again from where it was when they are off)
  const pause = (p: boolean) => { paused = p; clock.getDelta(); };
  // while a recording is made only __rec moves the room (the page's own polling must not)
  return { update: (d: any, sel: string | null) => { if (!recording) update(d, sel); }, ready, dispose, pause };
}

// ---------------------------------------------------------------- the recordings
// While a production runs, the graphics card is the production's: the room then plays short recordings of itself
// (frontend/public/studio3d/clips, made by tools/record_room.js), one for each part of the work, and draws nothing.
// The names, the task and the percent are live, over the recording. "live" and "rec" force one or the other.
export default function StudioRoom3D({ pid, compact, noHead, onFail }: { pid: string; compact?: boolean; noHead?: boolean; onFail?: () => void }) {
  const [real] = usePoll(() => api.get(`/api/projects/${pid}/activity`), 3000, [pid]);
  // the demo: a simulated production played in the room only (see studioNav.demoActivity)
  const [demo, setDemo] = useState<{ start: number; run: string } | null>(null);
  const [, setTick] = useState(0);
  useEffect(() => {
    if (!demo) return;
    const t = setInterval(() => {
      if ((Date.now() - demo.start) / 1000 > DEMO_LEN + 36) setDemo(null);
      setTick((k) => k + 1);
    }, 1000);
    return () => clearInterval(t);
  }, [demo]);
  const d = demo ? demoActivity((Date.now() - demo.start) / 1000, demo.run, NAMES) : real;
  const liveReal = real?.progress?.state === "running" || real?.progress?.state === "waiting";
  const [sel, setSel] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [mode, setModeS] = useState<RoomMode>(() => (localStorage.getItem("studio.room.mode") as RoomMode) || "auto");
  const setMode = (m: RoomMode) => { localStorage.setItem("studio.room.mode", m); setModeS(m); };
  const [clipFailed, setClipFailed] = useState(false);
  // recordings: always when chosen; on "auto" while a real production runs (not during the demo, which is for watching)
  const recOn = !clipFailed && !demo && (mode === "rec" || (mode === "auto" && liveReal));
  // the 3D room is built only once it is first shown (a page opened during a production never builds it)
  const [sceneWanted, setSceneWanted] = useState(!recOn);
  useEffect(() => { if (!recOn) setSceneWanted(true); }, [recOn]);
  const clip = clipFor(d);
  const host = useRef<HTMLDivElement>(null);
  const world = useRef<ReturnType<typeof buildScene> | null>(null);
  const last = useRef<any>(null);
  const selRef = useRef<string | null>(null);
  selRef.current = sel;

  useEffect(() => {
    if (!host.current || !sceneWanted) return;
    try {
      const w = buildScene(host.current, (lane) => setSel((s) => (s === lane ? null : lane)));
      world.current = w;
      w.ready.then(() => { setLoading(false); if (last.current) w.update(last.current, selRef.current); })
        .catch(() => onFail?.());
    } catch {
      onFail?.();
    }
    return () => { world.current?.dispose(); world.current = null; };
  }, [sceneWanted]);
  useEffect(() => { world.current?.pause(recOn); }, [recOn, loading]);
  useEffect(() => {
    if (!d) return;
    last.current = d;
    if (!loading) world.current?.update(d, sel);
  }, [d, sel, loading, demo]);

  const items: any[] = d?.items || [];
  const selItems = sel ? items.filter((i) => i.lane === sel).sort((a, b) => b.start - a.start).slice(0, 8) : [];
  const name = (id: string) => (d?.lanes || []).find((l: any) => l.id === id)?.name || NAMES[id] || id;
  return (
    <div className={`room room3d ${compact ? "compact" : ""}`}>
      {!noHead && d && <ProgressHead p={d.progress} compact={compact} />}
      {demo && <div className="r3-demo-note">🎬 הדגמה בלבד: הפקה מדומה שמתנגנת בחדר. שום דבר לא נשלח ולא משתנה בפרויקט.</div>}
      {recOn && (
        <div className="r3-rec" aria-label={`האולפן הווירטואלי (הקלטה): ${(d?.lanes || []).filter((l: any) => l.busy).map((l: any) => l.name).join(", ") || "אף סוכן לא עובד כרגע"}`}>
          <video key={clip} poster={`${A}clips/${clip}.jpg`} autoPlay muted loop playsInline>
            <source src={`${A}clips/${clip}.mp4`} type="video/mp4" />
            <source src={`${A}clips/${clip}.webm`} type="video/webm" onError={() => setClipFailed(true)} />
          </video>
          <div className="r3-rec-chips">
            {items.filter((i) => i.status === "running" && i.kind !== "turn_wait").slice(0, 6).map((i) => (
              <button key={i.id} className={`r3-chip ${sel === i.lane ? "on" : ""}`} onClick={() => setSel(sel === i.lane ? null : i.lane)}>
                <b>{name(i.lane)}</b> · {cut(i.title || "", 34)}
              </button>
            ))}
          </div>
          <div className="r3-rec-note">▶︎ הקלטה של החדר: כרטיס המסך פנוי להפקה</div>
        </div>
      )}
      <div className="r3-host" ref={host} role="img" style={recOn ? { display: "none" } : undefined}
           aria-label={`האולפן הווירטואלי: ${(d?.lanes || []).filter((l: any) => l.busy).map((l: any) => l.name).join(", ") || "אף סוכן לא עובד כרגע"}`}>
        {loading && sceneWanted && <div className="r3-loading">טוען את האולפן…</div>}
      </div>
      <div className="room-legend muted">
        {recOn ? "לחיצה על סוכן מראה מה הוא עשה" : <>גרירה מסובבת את החדר · גלגלת או צביטה מקרבת · לחיצה על רובוט מראה מה הוא עשה · <span className="rm-dot q">+N</span> משימות שמחכות לו בתור</>}
        <select className="small r3-mode" value={mode} onChange={(e) => setMode(e.target.value as RoomMode)} title="איך החדר מוצג">
          <option value="auto">חדר חי, הקלטה בזמן הפקה (חוסך כרטיס מסך)</option>
          <option value="live">תמיד חדר חי</option>
          <option value="rec">תמיד הקלטה</option>
        </select>
        {!liveReal && (
          <button className="small ghost r3-demo" onClick={() => setDemo(demo ? null : { start: Date.now(), run: "demo" + Date.now() })}>
            {demo ? "⏹ עצור הדגמה" : "🎬 הדגמה: הפקה מדומה בחדר"}
          </button>
        )}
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
