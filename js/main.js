import * as THREE from '../vendor/three.module.min.js';
import { OrbitControls } from '../vendor/jsm/controls/OrbitControls.js';
import { EffectComposer } from '../vendor/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from '../vendor/jsm/postprocessing/RenderPass.js';
import { GTAOPass } from '../vendor/jsm/postprocessing/GTAOPass.js';
import { OutputPass } from '../vendor/jsm/postprocessing/OutputPass.js';
import { createMaterials, SYS, studioEnvironment } from './materials.js';
import { XRay } from './xray.js';
import { FX, Target, Audio } from './fx.js';
import { lathe, CART } from './geom.js';
import { createPistol, PISTOL_SPECS } from './weapons/pistol.js';
import { SKINS, loadSkin } from './weapons/skin.js';
import { createRifle } from './weapons/rifle.js';

const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

// ── Renderer / scene ────────────────────────────────────────────────────────
const stage = $('#stage');
const COARSE = matchMedia('(pointer: coarse)').matches;
const renderer = new THREE.WebGLRenderer({ antialias: false, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(devicePixelRatio, COARSE ? 2 : 1.75));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.NeutralToneMapping; renderer.toneMappingExposure = 1.1;
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap;
stage.prepend(renderer.domElement);

const scene = new THREE.Scene();
const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = studioEnvironment(renderer); scene.environmentIntensity = 1.35;
// then swap in a photographed studio (HDRI, Poly Haven CC0): real soft boxes and room bounce in every reflection.
// The synthetic studio stays if the file can't load (offline, or a host that won't serve .hdr).
import('../vendor/jsm/loaders/HDRLoader.js').then(({ HDRLoader }) => new HDRLoader().loadAsync('./hdri/brown_photostudio_02_1k.hdr'))
  .then(tex => {
    tex.mapping = THREE.EquirectangularReflectionMapping;
    scene.environment = pmrem.fromEquirectangular(tex).texture; scene.environmentIntensity = 1.1;
    scene.environmentRotation.set(0, -0.6, 0);
    tex.dispose(); pmrem.dispose();
  })
  .catch(() => pmrem.dispose());
// backdrop gradients (opaque canvas: needed by the post-processing chain)
const gradTex = (stops) => {
  const c = document.createElement('canvas'); c.width = 4; c.height = 512; const g = c.getContext('2d');
  const gr = g.createLinearGradient(0, 0, 0, 512); stops.forEach(([o, col]) => gr.addColorStop(o, col));
  g.fillStyle = gr; g.fillRect(0, 0, 4, 512);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
};
const BG = {
  normal: gradTex([[0, '#efe4cc'], [0.62, '#dccaa6'], [1, '#bda57a']]),
  xray:   gradTex([[0, '#0d2230'], [0.6, '#0a1822'], [1, '#050c12']]),
  range:  gradTex([[0, '#9fc4dc'], [0.55, '#e6dcc2'], [1, '#cdb98f']]),
};
scene.background = BG.normal;
const camera = new THREE.PerspectiveCamera(32, 1, 5, 90000);
camera.position.set(40, 40, 330);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true; controls.dampingFactor = 0.08; controls.minDistance = 60; controls.maxDistance = 4000;

scene.add(new THREE.HemisphereLight(0xfff3dc, 0x4a3a22, 0.35));
const key = new THREE.DirectionalLight(0xfff6ea, 2.4); key.position.set(300, 700, 500); key.castShadow = true;
key.shadow.mapSize.set(2048, 2048); Object.assign(key.shadow.camera, { left: -700, right: 700, top: 700, bottom: -700, near: 10, far: 3000 }); key.shadow.bias = -0.0005;
scene.add(key);
const rim = new THREE.DirectionalLight(0xdce8ff, 1.6); rim.position.set(-500, 260, -600); scene.add(rim);
const top = new THREE.DirectionalLight(0xffffff, 0.8); top.position.set(-100, 900, 200); scene.add(top);

// ── Post-processing: MSAA scene target → ambient occlusion → tone map / sRGB
const rt = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4 });
const composer = new EffectComposer(renderer, rt);
composer.addPass(new RenderPass(scene, camera));
const gtao = new GTAOPass(scene, camera, 4, 4);
gtao.updateGtaoMaterial({ radius: 7, distanceExponent: 1.4, thickness: 4, scale: 1.1, samples: 12 });
gtao.blendIntensity = 0.85;
composer.addPass(gtao);
composer.addPass(new OutputPass());
let useAO = !COARSE;

const shadowFloor = new THREE.Mesh(new THREE.PlaneGeometry(6000, 6000), new THREE.ShadowMaterial({ opacity: 0.22 }));
shadowFloor.rotation.x = -Math.PI / 2; shadowFloor.receiveShadow = true; scene.add(shadowFloor);
const ground = (() => {
  const c = document.createElement('canvas'); c.width = c.height = 256; const g = c.getContext('2d');
  g.fillStyle = '#b9a47a'; g.fillRect(0, 0, 256, 256);
  for (let i = 0; i < 2500; i++) { g.fillStyle = `rgba(${90 + Math.random() * 60},${70 + Math.random() * 40},40,${Math.random() * 0.25})`; g.fillRect(Math.random() * 256, Math.random() * 256, 2, 2); }
  g.fillStyle = 'rgba(42,33,20,.35)'; g.fillRect(0, 0, 256, 3);
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(60, 12); t.colorSpace = THREE.SRGBColorSpace;
  const m = new THREE.Mesh(new THREE.PlaneGeometry(60000, 12000), new THREE.MeshStandardMaterial({ map: t, roughness: 1 }));
  m.rotation.x = -Math.PI / 2; m.position.x = 20000; m.receiveShadow = true; m.visible = false; scene.add(m); return m;
})();

const xr = new XRay(renderer);
const M = createMaterials();
const fx = new FX(scene);
const audio = new Audio();
fx.onCaseLand = () => audio.tink();

// weapons are built lazily on first selection (CSG + textures take time on phones)
const MAKERS = { ...Object.fromEntries(Object.keys(PISTOL_SPECS).map(k => [k, () => createPistol(M, xr, k)])), rifle: () => {
  const w = createRifle(M, xr); return Object.assign(w, { kind: 'rifle', floor: -185, cart: CART.r556, cal: 5.7 }); } };
const weapons = {}, states = {}, targets = {}, flyGeo = {};
function getWeapon(k) {
  if (!weapons[k]) {
    const w = weapons[k] = MAKERS[k]();
    xr.setMode(renderMode);
    states[k] = { mag: w.capacity, chambered: true, locked: false, dustOpen: false, auto: false, magOut: 0, magIn: true, cocked: true, safe: false };
    targets[k] = new Target(w.kind === 'rifle' ? 1000 : 500);
    flyGeo[k] = lathe(w.cart.bulletPts);
    // the procedural gun shows at once; the scanned model replaces its exterior when it arrives
    if (SKINS[k]) loadSkin(w, xr, SKINS[k], () => { xr.setMode(renderMode); if (W === w) applyFinish(); })
      .catch(e => console.warn('real model failed, keeping the procedural one', e));
  }
  return weapons[k];
}

const mount = new THREE.Group(); scene.add(mount);
let W, st, wid, target;
let view = 'studio', renderMode = 'normal';
let recoilOn = true;
const sim = { ctx: null, t: 0, tl: null, playing: true, done: true, fired: new Set(), evs: [] };
let simClock = 0, recoils = [], lastShot = null, triggerHeld = false, reloading = false;
let speedSel = 'auto';
let manualOn = false, grab = null, springBack = null, shake = 0;

// ── Time warp ("smart slow motion") ─────────────────────────────────────────
// 'auto': real time while looking at the pistol normally; smart slow motion in X-ray / cutaway
const smartOn = () => speedSel === 'smart' || (speedSel === 'auto' && renderMode !== 'normal');
function rateAt(t) {
  if (sim.ctx && (sim.ctx.mode === 'cock' || sim.ctx.mode === 'decock')) return 0.025;   // a thumb, not an explosion
  if (speedSel === 'auto' && !smartOn()) return 1;
  if (speedSel !== 'smart' && speedSel !== 'auto') return +speedSel;
  if (!sim.ctx || sim.ctx.mode !== 'fire') return 0.06;
  const tE = W.ball.tExit;
  const L = (a, b, u) => Math.exp(Math.log(a) + (Math.log(b) - Math.log(a)) * Math.min(1, Math.max(0, u)));
  if (t < -8) return 0.06;
  if (t < -1) return L(0.06, 0.012, (t + 8) / 7);
  if (t < 0) return L(0.012, 0.0015, t + 1);
  if (t < tE + 0.25) return 0.0015;
  if (t < tE + 2.5) return L(0.0015, 0.02, (t - tE - 0.25) / 2.25);
  if (t < W.cycleEnd) return 0.02;
  return 0.08;
}
const idleRate = () => smartOn() ? 0.08 : speedSel === 'auto' ? 1 : +speedSel;

// ── UI construction ─────────────────────────────────────────────────────────
const GUNS = [...Object.entries(PISTOL_SPECS).map(([k, p]) => [k, p.short, p.chip]), ['rifle', 'רובה M4', '5.56']];
$('#guns').innerHTML = GUNS.map(([k, n, c]) => `<button class="chip" data-w="${k}">${n}<i class="mono">${c}</i></button>`).join('');
$$('#guns .chip').forEach(b => b.onclick = () => selectWeapon(b.dataset.w));
// the field guide's "open in the lab" button
window.addEventListener('lab:select', e => { if (MAKERS[e.detail]) selectWeapon(e.detail); });
// don't burn GPU on the lab while the page is scrolled to the guide
let stageOn = true;
new IntersectionObserver(es => { stageOn = es[0].isIntersecting; }).observe(stage);

function buildSide() {
  $('#title').textContent = W.title; $('#desc').textContent = W.desc;
  $('#hud').innerHTML = `${W.hud}<br><span style="opacity:.7">${W.interactive ? 'DRAG SLIDE = RACK · TAP TRIGGER = FIRE' : 'HOVER = PART · CLICK = ISOLATE'}</span>`;
  $('#tab-cycle').innerHTML = `<p style="margin:0;font-size:13px;color:var(--mut)">לחץ "ירי" וצפה במחזור המלא. לחיצה על שלב קופצת אליו בציר הזמן. הזמנים נמדדים ממועד ההצתה (t=0).</p>` +
    W.phases.map((p, i) => `<div class="ph" data-i="${i}"><h4><em>${String(i + 1).padStart(2, '0')}</em>${p.title}<span class="mono">${fmtT(p.t0)}</span></h4><p>${p.text}</p></div>`).join('');
  $$('#tab-cycle .ph').forEach(el => el.onclick = () => jumpPhase(+el.dataset.i, el));
  const used = new Set(W.parts.map(p => p.sys));
  $('#tab-parts').innerHTML = `<div class="legend">${[...used].map(k => `<span><i style="background:#${SYS[k].color.toString(16).padStart(6, '0')}"></i>${SYS[k].he}</span>`).join('')}</div>` +
    W.parts.map(p => `<div class="part" data-k="${p.key}"><i style="background:#${SYS[p.sys].color.toString(16).padStart(6, '0')}"></i><div><b>${p.name}</b><p>${p.desc}</p></div></div>`).join('');
  $$('#tab-parts .part').forEach(el => el.onclick = () => isolate(el.dataset.k));
  $('#specs').innerHTML = W.specs.map(([k, v]) => `<div class="spec"><small>${k}</small><b>${v}</b></div>`).join('');
  $('#segFire').style.display = W.cyclicAuto ? 'inline-flex' : 'none';
  $('#rSl').textContent = `מהלך ${W.labels.s}`; $('#cSl').textContent = `מהלך ה${W.labels.s} (מ״מ) מול זמן`;
  $('#dist').textContent = `${W.targetDist / 1000} m`;
  setFireModeUI();
}
$$('#tabs button').forEach(b => b.onclick = () => {
  $$('#tabs button').forEach(x => x.classList.toggle('on', x === b));
  for (const t of ['cycle', 'parts', 'data']) $('#tab-' + t).hidden = t !== b.dataset.t;
});

function fmtT(t) {
  const a = Math.abs(t);
  if (a < 2) return `${t >= 0 ? '+' : '−'}${(a * 1000).toFixed(0)} µs`;
  return `${t >= 0 ? '+' : '−'}${a.toFixed(1)} ms`;
}

// ── Weapon selection ────────────────────────────────────────────────────────
function selectWeapon(k) {
  if (wid === k) return;
  if (target) scene.remove(target.group);
  W = getWeapon(k); wid = k; st = states[k]; target = targets[k];
  mount.clear(); mount.add(W.root);
  mount.position.copy(W.grip); W.root.position.copy(W.grip).negate();
  target.group.position.set(W.targetDist, 0, 0); scene.add(target.group);
  fx.clearCasings(); fx.setFloor(W.floor);
  shadowFloor.position.y = W.floor; ground.position.y = W.floor;
  $$('#guns .chip').forEach(b => b.classList.toggle('on', b.dataset.w === k));
  sim.ctx = null; sim.done = true; lastShot = null; recoils = [];
  xr.setHighlight(null);
  explodeTo = 0; for (const w of Object.values(weapons)) w.explode = 0; $('#tExplode').classList.remove('on');
  applyFinish();
  buildSide(); buildLabels(); setView(view, true); drawInset(); updateAmmo(); setupTicks(); updateReloadBtn();
}

function setView(v, reset) {
  view = v;
  $$('#segView button').forEach(b => b.classList.toggle('on', b.dataset.v === v));
  const range = v === 'range';
  ground.visible = range; shadowFloor.visible = !range;
  scene.fog = range ? new THREE.Fog(0xcdb98f, 3000, 60000) : null;
  scene.background = range ? BG.range : renderMode === 'xray' ? BG.xray : BG.normal;
  controls.enabled = !range;
  if (range) {
    // shooter's eye behind the sights (sight line ≈ 20 mm above the bore on the pistol, ≈ 60 mm on the M4)
    camera.fov = W.kind === 'rifle' ? 16 : 22;
    if (W.kind === 'rifle') camera.position.set(-640, 54, 0); else camera.position.set(-720, 26, 0);
    controls.target.set(W.targetDist, W.kind === 'rifle' ? 54 : 26, 0);
    camera.lookAt(controls.target); camera.updateMatrixWorld();
  } else {
    camera.fov = 32;
    // keep the whole weapon in frame on narrow (portrait) screens
    const k = Math.max(1, 1.45 / camera.aspect);
    controls.target.copy(W.camera.target);
    camera.position.copy(W.camera.pos).sub(W.camera.target).multiplyScalar(k).add(W.camera.target);
    mount.rotation.set(0, 0, 0);
  }
  camera.updateProjectionMatrix();
}
$$('#segView button').forEach(b => b.onclick = () => setView(b.dataset.v, true));

function setRender(m) {
  renderMode = m; xr.setMode(m);
  stage.classList.toggle('xray', m === 'xray');
  $$('#segRender button').forEach(b => b.classList.toggle('on', b.dataset.m === m));
  renderer.toneMappingExposure = m === 'xray' ? 1.2 : 1.1;
  key.castShadow = m !== 'xray';
  scene.background = view === 'range' ? BG.range : m === 'xray' ? BG.xray : BG.normal;
}
$$('#segRender button').forEach(b => b.onclick = () => setRender(b.dataset.m));

function isolate(k) {
  const next = xr.highlight === k ? null : k;
  xr.setHighlight(next);
  $$('#tab-parts .part').forEach(el => el.classList.toggle('on', el.dataset.k === next));
}

// ── Ammo HUD ───────────────────────────────────────────────────────────────
function updateAmmo() {
  const n = st.magIn ? st.mag : 0, cap = W.capacity;
  const status = st.safe ? 'SAFE' : !st.magIn ? 'NO MAGAZINE' : st.locked ? 'SLIDE/BOLT LOCKED' : st.cocked === false ? 'UNCOCKED' : st.auto && W.cyclicAuto ? 'AUTO' : 'SEMI';
  $('#ammo').innerHTML = `<b>${st.magIn ? n : '—'}<span style="display:inline;font-size:16px"> + ${st.chambered ? 1 : 0}</span></b><span>${status}</span><div class="pips">${Array.from({ length: cap }, (_, i) => `<i class="${i < n ? '' : 'x'}"></i>`).join('')}</div>`;
}
function toast(msg, ms = 1800) {
  const el = $('#toast'); el.textContent = msg; el.style.display = 'block';
  clearTimeout(toast.h); toast.h = setTimeout(() => el.style.display = 'none', ms);
}

const buzz = (ms) => { try { navigator.vibrate?.(ms); } catch {} };

// ── Finishes ───────────────────────────────────────────────────────────────
// polymer pistols: slide colour + frame colour; steel pistols: the whole gun
const FINISHES = [
  { name: 'שחור', slide: [0x3a3c41, 0.62, 0.42], frame: 0x2a2b2e, steel: [0x2b2d31, 0.7, 0.38] },
  { name: 'חול (FDE)', slide: [0x3a3c41, 0.62, 0.42], frame: 0x8f7a5a, steel: [0x8f7a5a, 0.1, 0.6] },
  { name: 'ירוק זית', slide: [0x3a3c41, 0.62, 0.42], frame: 0x515a3b, steel: [0x515a3b, 0.1, 0.6] },
  { name: 'כסוף', slide: [0xc3c6cc, 0.95, 0.24], frame: 0x2a2b2e, steel: [0xc3c6cc, 0.95, 0.26] },
];
let finishI = 0;
function applyFinish() {
  const f = FINISHES[finishI], fm = W.finishMats;
  $('#finName').textContent = f.name;
  $('#tFinish').hidden = !fm;
  if (!fm) return;
  const set = (m, [c, me, ro]) => { m.color.setHex(c); m.metalness = me; m.roughness = ro; };
  set(fm.slide, fm.polymer ? f.slide : f.steel);
  if (fm.polymer) fm.frame.color.setHex(f.frame); else set(fm.frame, f.steel);
  // the cutaway uses clipped copies of these materials: keep them in step
  // scanned model: black = its own textures; other finishes repaint the part (keeps the surface detail)
  const r = fm.real, repaint = (mats, on, [c, me, ro]) => { for (const m of mats) { const o = m.userData.orig;
    m.map = on ? null : o.map; m.color.setHex(on ? c : o.color); m.metalness = on ? me : o.metalness; m.roughness = on ? ro : o.roughness; m.needsUpdate = true; } };
  if (r) { repaint(r.slide, f.slide[0] !== FINISHES[0].slide[0], f.slide); repaint(r.frame, finishI !== 0 && f.frame !== FINISHES[0].frame, [f.frame, 0, 0.7]); }
  const own = m => m === fm.slide || m === fm.frame || r?.slide.includes(m) || r?.frame.includes(m);
  W.root.traverse(o => { const d = o.userData; if (d.mats?.cut && d.mats.cut !== d.base && own(d.base)) { d.mats.cut.copy(d.base); d.mats.cut.clippingPlanes = [xr.plane]; d.mats.cut.side = THREE.FrontSide; } });
}
function setFinish(i) { finishI = i % FINISHES.length; applyFinish(); }
$('#tFinish').onclick = () => setFinish(finishI + 1);

// ── Exploded view ──────────────────────────────────────────────────────────
let explodeTo = 0;
function toggleExplode() {
  if (!W.labelAnchors) { toast('תצוגה מפורקת זמינה לאקדח'); return; }
  if (busy() || manualOn) return;
  explodeTo = explodeTo ? 0 : 1;
  $('#tExplode').classList.toggle('on', !!explodeTo);
  audio.ensure(); audio.click(0.2, 1800);
  if (explodeTo) { dismissCoach(); const k = Math.max(1, 1.45 / camera.aspect) * 1.25; controls.target.copy(W.camera.target).add(new THREE.Vector3(0, 20, 0)); camera.position.copy(W.camera.pos).sub(W.camera.target).multiplyScalar(k).add(controls.target); }
}
$('#tExplode').onclick = toggleExplode;
const labelsEl = $('#labels');
function buildLabels() {
  labelsEl.innerHTML = (W.labelAnchors || []).map(([k]) => `<span>${W.parts.find(p => p.key === k)?.name || k}</span>`).join('');
}
const _lp = new THREE.Vector3();
function updateLabels() {
  const on = W.labelAnchors && W.explode > 0.85 && view !== 'range';
  labelsEl.classList.toggle('on', !!on);
  if (!on) return;
  const els = labelsEl.children, w = stage.clientWidth, h = stage.clientHeight;
  W.labelAnchors.forEach(([, obj, p], i) => {
    _lp.set(...p); obj.localToWorld(_lp); _lp.project(camera);
    els[i].style.left = ((_lp.x + 1) / 2 * w) + 'px'; els[i].style.top = ((1 - _lp.y) / 2 * h - 14) + 'px';
  });
}

// ── Coach marks (first visit) ──────────────────────────────────────────────
let coachOn = !localStorage.getItem('gunlab.coached');
const coach = $('#coach');
function dismissCoach() { if (!coachOn) return; coachOn = false; coach.classList.add('off'); try { localStorage.setItem('gunlab.coached', '1'); } catch {} }
function updateCoach() {
  const show = coachOn && W.interactive && view === 'studio' && !W.explode;
  coach.style.display = show ? '' : 'none';
  if (!show) return;
  const r = cv.getBoundingClientRect();
  const [a, b] = W.slideAxis(), pa = toScreen(a.set(-82, 8, 13).applyMatrix4(W.root.matrixWorld), r), pb = toScreen(b.set(-112, 8, 13).applyMatrix4(W.root.matrixWorld), r);
  const ch = $('#coachRack'); ch.style.left = pa.x + 'px'; ch.style.top = pa.y + 'px';
  ch.style.setProperty('--dx', (pb.x - pa.x).toFixed(0)); ch.style.setProperty('--dy', (pb.y - pa.y).toFixed(0));
  const pt = toScreen(_lp.set(-13, -38, 4).applyMatrix4(W.root.matrixWorld), r);
  const ct = $('#coachTrig'); ct.style.left = pt.x + 'px'; ct.style.top = pt.y + 'px';
}

// ── Immersive (full-screen stage) ──────────────────────────────────────────
function setImmersive(on) {
  document.body.classList.toggle('immersive', on);
  if (on && document.documentElement.requestFullscreen && !COARSE) document.documentElement.requestFullscreen().catch(() => {});
  if (!on && document.fullscreenElement) document.exitFullscreen().catch(() => {});
  resize.narrow = undefined; setTimeout(resize, 60);
}
$('#tFull').onclick = () => setImmersive(true);
$('#iExit').onclick = () => setImmersive(false);
$('#iMag').onclick = () => { if (W.kind === 'pistol' && st.magIn && (st.mag < W.capacity || st.locked)) reload(); else if (W.kind === 'pistol' && st.magIn) dropMag(); else reload(); };
document.addEventListener('fullscreenchange', () => { if (!document.fullscreenElement && document.body.classList.contains('immersive')) setImmersive(false); });

// ── Cycle control ──────────────────────────────────────────────────────────
function restCtx() { return { mode: 'rest', mag: st.mag, chambered: st.chambered, locked: st.locked, dustOpen: st.dustOpen, auto: st.auto && W.cyclicAuto, magIn: st.magIn, cocked: st.cocked, safe: st.safe }; }
function updateReloadBtn() { $('#reload').textContent = st.magIn ? 'החלפת מחסנית' : 'הכנס מחסנית'; }

function startCycle(ctx) {
  sim.ctx = ctx; sim.tl = W.timeline(ctx); sim.t = sim.tl.start; sim.done = false; sim.playing = true;
  sim.fired = new Set(); sim.evs = W.events(ctx).sort((a, b) => a.t - b.t);
  setPlayUI(); setupTicks();
}

function pullTrigger() {
  if (reloading) return;
  audio.ensure();
  if (sim.ctx && !sim.done) return;
  if (manualOn) return;
  if (W.explode > 0.01) { toast('האקדח מפורק. הרכב אותו קודם (כפתור "פירוק")'); return; }
  if (W.kind === 'pistol') {
    const hammer = W.firing === 'hammer', da = W.trig === 'DASA' && !st.cocked;
    if (st.safe) { startCycle({ ...restCtx(), mode: 'dry', strikerFall: false }); toast('נצרת האגודל פעילה. לחץ עליה כדי לעבור ל"אש"'); return; }
    if (st.locked) { startCycle({ ...restCtx(), mode: 'dry', strikerFall: false }); toast('המחלק פתוח, ולכן ההדק מנותק. שחרר את המחלק דרך עצר המחלק או משיכה קלה לאחור'); return; }
    if (!st.cocked && !da) {
      startCycle({ ...restCtx(), mode: 'dry', strikerFall: false });
      toast(hammer ? 'הפטיש למטה, ובפעולה יחידה ההדק לא דורך אותו. לחץ על הפטיש כדי לדרוך, או משוך את המחלק' : 'הנוקר לא דרוך, ולכן ההדק "מת". משוך את המחלק לאחור כדי לדרוך');
      return;
    }
    if (!st.chambered) {
      startCycle({ ...restCtx(), mode: 'dry', strikerFall: true, da });
      toast(da ? 'קליק בפעולה כפולה. בית הבליעה ריק, וההדק דרך ושחרר את הפטיש בעצמו. משוך את המחלק כדי להזין' : 'קליק. בית הבליעה ריק. משוך את המחלק לאחור והזן כדור');
      return;
    }
    const feeds = st.magIn && st.mag > 0, lockBack = st.magIn && st.mag === 0;
    const ctx = { mode: 'fire', mag: st.mag, chambered: true, feeds, lockBack, magIn: st.magIn, cocked: true, da, chain: false };
    if (da) toast('פעולה כפולה (DA): ההדק דורך את הפטיש ואז משחרר אותו', 1500);
    lastShot = { ctx: { ...ctx }, state: { ...st } };
    startCycle(ctx); return;
  }
  if (st.locked || !st.chambered) {
    startCycle({ ...restCtx(), mode: 'dry' });
    toast(W.kind === 'pistol' ? 'אין כדור בבית הבליעה, והמחלק פתוח. החלף מחסנית (R)' : 'אין כדור בבית הבליעה, והבריח פתוח. החלף מחסנית (R)');
    return;
  }
  const ctx = { mode: 'fire', mag: st.mag, chambered: true, feeds: st.mag > 0, lockBack: st.mag === 0, dustOpen: st.dustOpen, auto: st.auto && W.cyclicAuto, chain: false };
  lastShot = { ctx: { ...ctx }, state: { ...st } };
  startCycle(ctx);
}

function endCycle() {
  const c = sim.ctx; sim.done = true;
  if (c.mode === 'fire') {
    st.chambered = c.feeds; st.dustOpen = true;
    if (c.feeds) st.mag = c.mag - 1; else if (st.magIn) st.mag = 0;
    st.locked = W.kind === 'pistol' ? !!c.lockBack : !c.feeds;
    st.cocked = W.firing === 'hammer' ? true : !st.locked;
  } else if (c.mode === 'release') {
    const feeds = st.magIn && st.mag > 0;
    if (feeds) st.mag -= 1;
    st.chambered = feeds; st.locked = false; st.cocked = true;
  } else if (c.mode === 'dry' && c.strikerFall) st.cocked = false;
  else if (c.mode === 'decock') st.cocked = false;
  else if (c.mode === 'cock') st.cocked = true;
  updateAmmo();
  if (c.mode === 'fire' && c.auto && triggerHeld && st.chambered && c.release == null) {
    const ctx = { mode: 'fire', mag: st.mag, chambered: true, feeds: st.mag > 0, lockBack: st.mag === 0, dustOpen: true, auto: true, chain: true };
    lastShot = { ctx: { ...ctx }, state: { ...st } };
    startCycle(ctx);
  } else { sim.playing = false; setPlayUI(); }
}

function releaseTrigger() {
  triggerHeld = false; $('#fire').classList.remove('hold');
  if (sim.ctx && !sim.done && sim.ctx.auto && sim.ctx.release == null) sim.ctx.release = sim.t;
}

function reload() {
  if (reloading || manualOn || (sim.ctx && !sim.done)) return;
  audio.ensure(); reloading = true; sim.ctx = null;
  const t0 = performance.now(), D = 420;
  const pistol = W.kind === 'pistol';
  const insertOnly = !st.magIn;
  if (!insertOnly) audio.click(0.3, 1500);
  st.magIn = true;
  const step = () => {
    let u = (performance.now() - t0) / D;
    if (insertOnly) u = Math.max(u + 1.35, 1.35);
    if (u < 1) st.magOut = u * u;
    else if (u < 1.35) { st.magOut = 1; if (st.mag !== W.capacity) { st.mag = W.capacity; updateAmmo(); } }
    else if (u < 2.35) { st.magOut = 1 - (1 - Math.pow(1 - (u - 1.35), 2)); if (st.mag !== W.capacity) { st.mag = W.capacity; updateAmmo(); } }
    else {
      st.magOut = 0; reloading = false; audio.clank(0.4); updateAmmo(); updateReloadBtn();
      if (st.locked) {
        if (pistol) toast('מחסנית בפנים. לחץ על עצר המחלק, או משוך את המחלק מעט לאחור ושחרר, כדי להזין כדור', 2600);
        else startCycle({ mode: 'release', mag: st.mag, chambered: false, dustOpen: st.dustOpen, auto: st.auto && W.cyclicAuto, magIn: true });
      } else if (pistol && !st.chambered) toast('מחסנית בפנים. משוך את המחלק לאחור כדי להזין כדור', 2400);
      return;
    }
    requestAnimationFrame(step);
  };
  step();
}

// magazine catch: the magazine drops free
function dropMag() {
  if (reloading || !st.magIn || (sim.ctx && !sim.done)) return;
  audio.ensure(); audio.click(0.3, 1500); reloading = true; sim.ctx = null;
  const t0 = performance.now();
  const step = () => {
    const u = (performance.now() - t0) / 520;
    if (u < 1) { st.magOut = u * u; requestAnimationFrame(step); return; }
    st.magOut = 0; st.magIn = false; reloading = false; updateAmmo(); updateReloadBtn();
    toast(st.chambered ? 'המחסנית בחוץ, אבל עדיין יש כדור בבית הבליעה' : 'המחסנית בחוץ');
  };
  step();
}
function releaseSlide() {
  if (!st.locked || (sim.ctx && !sim.done) || manualOn) return;
  audio.ensure(); audio.click(0.25, 2600);
  startCycle({ mode: 'release', mag: st.mag, chambered: false, magIn: st.magIn, cocked: true });
}

function replay() {
  if (!lastShot || (sim.ctx && !sim.done)) return;
  Object.assign(st, lastShot.state); updateAmmo();
  startCycle({ ...lastShot.ctx, chain: false, release: undefined });
}

function jumpPhase(i, el) {
  if (!sim.ctx || sim.ctx.mode !== 'fire') { el.classList.toggle('open'); return; }
  const p = W.phases[i];
  sim.t = Math.max(sim.tl.start, Math.min(sim.tl.end, p.t0 + (p.t1 - p.t0) * 0.15)); sim.playing = false; setPlayUI();
}

function setPlayUI() { $('#play').textContent = sim.playing && !sim.done ? '❚❚' : '▶︎'; }
function togglePlay() {
  if (!sim.ctx) return;
  if (sim.done && sim.t >= sim.tl.end - 1e-6) { sim.t = sim.tl.start; }
  if (sim.done) { sim.playing = !sim.playing; if (sim.playing) sim.donePlayback = true; }
  else sim.playing = !sim.playing;
  setPlayUI();
}
function stepT(dir) {
  if (!sim.ctx) return;
  sim.playing = false; setPlayUI();
  const r = Math.min(0.08, rateAt(sim.t));
  sim.t = Math.max(sim.tl.start, Math.min(sim.tl.end, sim.t + dir * Math.max(0.002, r * 16 * 3)));
}

function setFireModeUI() { $$('#segFire button').forEach(b => b.classList.toggle('on', (b.dataset.f === 'auto') === !!st.auto)); }
$$('#segFire button').forEach(b => b.onclick = () => { st.auto = b.dataset.f === 'auto'; setFireModeUI(); if (sim.done) sim.ctx = null; updateAmmo(); audio.click(0.15, 2500); });

// buttons & keys
const fireBtn = $('#fire');
fireBtn.addEventListener('pointerdown', e => { e.preventDefault(); triggerHeld = true; fireBtn.classList.add('hold'); pullTrigger(); });
window.addEventListener('pointerup', () => triggerHeld && releaseTrigger());
$('#reload').onclick = reload;
$('#replay').onclick = replay;
$('#play').onclick = togglePlay;
$('#back').onclick = () => stepT(-1);
$('#fwd').onclick = () => stepT(1);
$('#recoil').onclick = e => { recoilOn = !recoilOn; e.currentTarget.classList.toggle('on', recoilOn); };
$('#sound').onclick = e => { audio.on = !audio.on; e.currentTarget.classList.toggle('on', audio.on); };
$('#speed').onchange = e => { speedSel = e.target.value; e.target.blur(); };
const scrub = $('#scrub'); let scrubbing = false;
scrub.addEventListener('input', () => {
  if (!sim.ctx) return; scrubbing = true; sim.playing = false; setPlayUI();
  sim.t = sim.tl.start + (sim.tl.end - sim.tl.start) * scrub.value / 1000;
});
scrub.addEventListener('change', () => scrubbing = false);
window.addEventListener('keydown', e => {
  if (e.target.tagName === 'SELECT' || e.target.tagName === 'INPUT') return;
  if (e.code === 'Space') { e.preventDefault(); if (!e.repeat) { triggerHeld = true; fireBtn.classList.add('hold'); pullTrigger(); } }
  else if (e.code === 'KeyR') reload();
  else if (e.code === 'KeyX') setRender(renderMode === 'xray' ? 'normal' : 'xray');
  else if (e.code === 'KeyC') setRender(renderMode === 'cut' ? 'normal' : 'cut');
  else if (e.code === 'KeyP') togglePlay();
  else if (e.code === 'ArrowLeft') stepT(document.dir === 'rtl' ? 1 : -1);
  else if (e.code === 'ArrowRight') stepT(document.dir === 'rtl' ? -1 : 1);
  else if (e.code === 'Digit1') selectWeapon('pistol');
  else if (e.code === 'Digit2') selectWeapon('rifle');
  else if (e.code === 'KeyV') setView(view === 'range' ? 'studio' : 'range', true);
  else if (e.code === 'KeyE') toggleExplode();
  else if (e.code === 'KeyF') setFinish(finishI + 1);
  else if (e.code === 'Escape') setImmersive(false);
});
window.addEventListener('keyup', e => { if (e.code === 'Space') releaseTrigger(); });

function setupTicks() {
  const el = $('#ticks');
  if (!sim.ctx || sim.ctx.mode !== 'fire') { el.innerHTML = ''; return; }
  const { start, end } = sim.tl;
  el.innerHTML = W.phases.map((p, i) => `<span style="left:${(p.t0 - start) / (end - start) * 100}%" title="${p.title}"></span>`).join('') +
    `<b style="position:absolute;left:${(0 - start) / (end - start) * 100}%;top:6px;font-weight:700;color:var(--hot)">t=0</b>`;
}

// ── Events from the mechanism ───────────────────────────────────────────────
const _v = new THREE.Vector3(), _d = new THREE.Vector3();
function handleEvent(ev) {
  const rate = rateAt(ev.t);
  switch (ev.type) {
    case 'sear': audio.click(0.18, 4200); break;
    case 'dryclick': audio.click(0.25, 3800); break;
    case 'deadtrigger': audio.click(0.06, 1800); break;
    case 'shot': audio.shot(W.kind, rate); break;
    case 'muzzle': {
      const pos = W.muzzleWorld(new THREE.Vector3()), dir = W.boreDir(new THREE.Vector3());
      fx.muzzleFlash(pos, dir, W.kind === 'rifle' ? 1.25 : 0.8);
      recoils.push(simClock);
      if (rate > 0.3) { shake = W.kind === 'rifle' ? 2.2 : 3.2; buzz(W.kind === 'rifle' ? 22 : 35); }
      const sd = W.kind === 'rifle' ? 0.00035 : 0.0011;
      const gauss = () => (Math.random() + Math.random() + Math.random() - 1.5) * 1.15;
      const d = dir.clone(); d.y += gauss() * sd; d.z += gauss() * sd; d.normalize();
      const dist = (W.targetDist - pos.x) / d.x;
      const cal = W.cal;
      fx.launchBullet(flyGeo[wid], M.copper, pos, d, W.ball.vMuzzle, dist, p => {
        const hit = target.addHit(p, cal);
        $('#score').textContent = `${hit.score ? hit.score : 'MISS'} · ${target.hits.length}`;
        drawInset(); audio.hit();
      });
      break;
    }
    case 'eject': {
      const v = W.ejectVel().applyQuaternion(mount.quaternion);
      fx.ejectCase(W.ejectCase, v); break;
    }
    case 'ejectLive': {
      const v = W.ejectVel().multiplyScalar(0.45).applyQuaternion(mount.quaternion);
      fx.ejectCase(W.ejectCase, v, { live: true }); audio.click(0.15, 3000);
      toast('כדור חי נפלט מחלון הפליטה', 1400); break;
    }
    case 'gasvent': fx.ventGas(W.gasWorld(_v), _d.set(0, 0.2, 1)); break;
    case 'bufferhit': audio.clank(0.12); break;
    case 'battery': audio.clank(0.3); break;
    case 'lockback': audio.clank(0.35); toast(W.kind === 'pistol' ? 'המחסנית ריקה. עצר המחלק השאיר את המחלק פתוח' : 'המחסנית ריקה. עצר הבריח השאיר את הבריח פתוח'); break;
    case 'reset': audio.click(0.2, 5200); break;
    case 'decock': audio.clank(0.18); buzz(12); toast('הפטיש ירד בבטחה. הירייה הבאה תהיה בפעולה כפולה (DA)', 2000); break;
    case 'cocked': audio.click(0.3, 2600); toast('הפטיש דרוך. הירייה הבאה בפעולה יחידה (SA)', 1500); break;
  }
}

// ── Picking & hands-on interaction ────────────────────────────────────────
// hover = name of the part; drag the slide = rack; tap the trigger = fire;
// tap the slide stop / magazine catch = operate it; tap any other part = isolate it.
const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
const cv = renderer.domElement;
let hoverPart = null, downAt = null;
const setNdc = (e) => { const r = cv.getBoundingClientRect(); ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1); return r; };
function hitsAt() {
  ray.setFromCamera(ndc, camera);
  return ray.intersectObject(W.root, true).filter(h => h.object.visible && h.object.userData.part && isVisible(h.object));
}
const busy = () => reloading || (sim.ctx && !sim.done);
const toScreen = (v, r) => { const p = v.clone().project(camera); return new THREE.Vector2((p.x + 1) / 2 * r.width, (1 - p.y) / 2 * r.height); };

cv.addEventListener('pointerdown', e => {
  downAt = [e.clientX, e.clientY];
  if (view === 'range' || !W.interactive || e.button > 0) return;
  const r = setNdc(e);
  const h = hitsAt()[0]; if (!h) return;
  const act = W.actionFor(h.object.userData.part); if (!act) return;
  if (springBack || manualOn || W.explode > 0.01) return;
  dismissCoach();
  e.stopImmediatePropagation(); e.preventDefault();       // keep OrbitControls from rotating
  audio.ensure();
  if (act === 'rack') {
    if (busy()) return;
    if (st.safe) { toast('נצרת האגודל נועלת גם את המחלק. הורד אותה קודם'); return; }
    scene.updateMatrixWorld(true);
    const [a, b] = W.slideAxis(), pa = toScreen(a, r), pb = toScreen(b, r);
    const d = pb.clone().sub(pa), pxmm = d.length() / 10;
    if (pxmm < 0.05) return;                               // looking straight down the bore
    const s0 = W.manual.begin(st);
    manualOn = true; sim.ctx = null;
    grab = { id: e.pointerId, x: e.clientX, y: e.clientY, dir: d.normalize(), pxmm, s0 };
    cv.setPointerCapture(e.pointerId); cv.style.cursor = 'grabbing';
    $('#tip').style.display = 'none';
  } else if (act === 'trigger') {
    grab = { id: e.pointerId, trigger: true };
    cv.setPointerCapture(e.pointerId);
    triggerHeld = true; pullTrigger();
  } else { downAt = null; doAction(act); }
}, { capture: true });

function doAction(act) {
  if (false) {
  } else if (act === 'slidestop') {
    if (st.locked) releaseSlide(); else toast('עצר המחלק מורם רק כשהמחלק נשאר פתוח');
    downAt = null;
  } else if (act === 'magcatch') {
    if (st.magIn) dropMag(); else toast('אין מחסנית. לחץ על "הכנס מחסנית" (R)');
    downAt = null;
  } else if (act === 'hammer') {
    downAt = null;
    if (busy()) return;
    if (st.locked) toast('המחלק פתוח, והפטיש כבר דרוך');
    else if (st.cocked) toast('הפטיש כבר דרוך. ' + (W.safety === 'decocker' ? 'כדי להוריד אותו בבטחה, לחץ על מפרק הפטיש שעל המחלק' : 'לחיצה על ההדק תירה'));
    else { audio.click(0.2, 2200); startCycle({ ...restCtx(), mode: 'cock' }); }
  } else if (act === 'safety') {
    downAt = null;
    if (busy()) return;
    if (!st.cocked && !st.safe) toast('בדגם הזה אפשר להפעיל נצרה רק כשהפטיש דרוך');
    else { st.safe = !st.safe; audio.click(0.25, 3000); updateAmmo(); toast(st.safe ? 'נצור: הצלב והמחלק נעולים' : 'אש: הנצרה למטה', 1200); }
  } else if (act === 'decock') {
    downAt = null;
    if (busy()) return;
    if (!st.cocked || st.locked) toast('הפטיש כבר למטה');
    else { audio.click(0.25, 2200); startCycle({ ...restCtx(), mode: 'decock' }); }
  }
}

cv.addEventListener('pointermove', e => {
  if (grab && grab.id === e.pointerId && !grab.trigger) {
    const s = grab.s0 + ((e.clientX - grab.x) * grab.dir.x + (e.clientY - grab.y) * grab.dir.y) / grab.pxmm;
    for (const ev of W.manual.set(s)) handleManual(ev);
    return;
  }
  const r = setNdc(e);
  pickAt(e.clientX - r.left, e.clientY - r.top);
});
function endGrab(e) {
  if (!grab || grab.id !== e.pointerId) return;
  if (grab.trigger) { releaseTrigger(); grab = null; downAt = null; return; }
  grab = null; downAt = null; cv.style.cursor = '';
  // the recoil spring takes over: the slide snaps forward (or onto the slide stop)
  const from = W.manual.m.s, to = W.manual.restTarget();
  if (Math.abs(from - to) < 0.05) { finishManual(); return; }
  springBack = { from, to, t0: performance.now(), D: 30 + 2.2 * Math.abs(from - to) };
}
cv.addEventListener('pointerup', endGrab);
cv.addEventListener('pointercancel', endGrab);
function stepSpring(now) {
  const u = Math.min(1, (now - springBack.t0) / springBack.D);
  const s = springBack.from + (springBack.to - springBack.from) * u * u;
  for (const ev of W.manual.set(s)) handleManual(ev);
  if (u >= 1) { springBack = null; finishManual(); }
}
function handleManual(ev) {
  scene.updateMatrixWorld(true);
  W.pose(0, { mode: 'manual' }); scene.updateMatrixWorld(true);
  if (ev.type === 'ejectLive') handleEvent({ type: 'ejectLive', t: 0 });
  else if (ev.type === 'battery') { audio.clank(0.32); buzz(18); }
}
function finishManual() {
  const m = W.manual.m, wasLocked = st.locked, hadRound = st.chambered;
  W.manual.commit(st); manualOn = false;
  updateAmmo();
  if (st.locked && !wasLocked) { audio.clank(0.3); toast('המחסנית ריקה. עצר המחלק השאיר את המחלק פתוח'); }
  else if (!st.locked && m.sMax >= 34 && st.chambered && !hadRound) toast('כדור הוזן לבית הבליעה. האקדח דרוך, לחץ על ההדק');
  else if (!st.locked && m.sMax < 12 && m.sMax > 2) toast(st.chambered ? 'בדיקת בית בליעה: יש כדור ✓' : 'בדיקת בית בליעה: ריק', 1500);
  else if (!st.locked && m.sMax >= 34 && !st.chambered) toast(st.magIn ? 'המחסנית ריקה. אין כדור בבית הבליעה' : 'אין מחסנית. בית הבליעה ריק');
}

cv.addEventListener('pointerleave', () => { $('#tip').style.display = 'none'; hoverPart = null; if (!grab) ndc.set(0, 0); });
cv.addEventListener('pointerup', e => {
  if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 5) return;
  if (view === 'range') { triggerHeld = true; pullTrigger(); setTimeout(releaseTrigger, 120); return; }
  if (hoverPart) { isolate(hoverPart); $$('#tabs button')[1].click(); scrollInside(document.querySelector(`#tab-parts .part[data-k="${hoverPart}"]`), true); }
  else if (xr.highlight) isolate(xr.highlight);
});
function pickAt(x, y) {
  if (view === 'range') { $('#tip').style.display = 'none'; return; }
  const hits = hitsAt();
  const tip = $('#tip');
  if (!hits.length) { tip.style.display = 'none'; hoverPart = null; cv.style.cursor = ''; return; }
  const act = W.interactive && !W.explode ? W.actionFor(hits[0].object.userData.part) : null;
  // in X-ray / cut prefer the innermost moving part over the ghost shell
  let h = hits[0];
  if (renderMode !== 'normal' && !act) h = hits.find(x => x.object.userData.xr !== 'shell') || h;
  const key = h.object.userData.part, p = W.parts.find(q => q.key === key);
  if (!p) return;
  hoverPart = key; cv.style.cursor = act === 'rack' ? 'grab' : 'pointer';
  tip.innerHTML = `<b>${p.name}</b><span style="opacity:.75">${SYS[p.sys].he}</span>` + (act ? `<br><span style="color:var(--acc2,#ffb02e)">${W.hints[act]}</span>` : '');
  tip.style.display = 'block'; tip.style.left = Math.min(x + 14, stage.clientWidth - 270) + 'px'; tip.style.top = (y + 14) + 'px';
}
function isVisible(o) { for (let p = o; p; p = p.parent) if (!p.visible) return false; return true; }

// ── Charts ──────────────────────────────────────────────────────────────────
function drawChart(cv, xmax, ymax, f, tNow, color, fill) {
  const g = cv.getContext('2d'), w = cv.width, h = cv.height, pad = 6;
  g.clearRect(0, 0, w, h);
  g.strokeStyle = css('--line'); g.lineWidth = 1; g.globalAlpha = 0.6;
  for (let i = 1; i < 4; i++) { g.beginPath(); g.moveTo(0, h * i / 4); g.lineTo(w, h * i / 4); g.stroke(); }
  g.globalAlpha = 1;
  const X = t => pad + (t / xmax) * (w - 2 * pad), Y = v => h - pad - (v / ymax) * (h - 2 * pad);
  g.beginPath(); g.moveTo(X(0), Y(0));
  for (let i = 0; i <= 220; i++) { const t = xmax * i / 220; g.lineTo(X(t), Y(f(t))); }
  g.strokeStyle = color; g.lineWidth = 2.5; g.stroke();
  g.lineTo(X(xmax), Y(0)); g.closePath(); g.fillStyle = fill; g.fill();
  if (tNow != null && tNow >= 0 && tNow <= xmax) {
    g.strokeStyle = css('--ink'); g.lineWidth = 1.5; g.beginPath(); g.moveTo(X(tNow), 0); g.lineTo(X(tNow), h); g.stroke();
    g.fillStyle = css('--hot'); g.beginPath(); g.arc(X(tNow), Y(f(tNow)), 5, 0, Math.PI * 2); g.fill();
  }
}
function drawInset() {
  const cv = $('#insetCv'), g = cv.getContext('2d');
  g.drawImage(target.canvas, 0, 0, cv.width, cv.height);
  if (!target.hits.length) $('#score').textContent = '—';
}

// ── Resize ──────────────────────────────────────────────────────────────────
function resize() {
  const w = stage.clientWidth, h = stage.clientHeight;
  renderer.setSize(w, h, false); composer.setPixelRatio(renderer.getPixelRatio()); composer.setSize(w, h);
  camera.aspect = w / h; camera.updateProjectionMatrix();
  const narrow = camera.aspect < 1.2;
  if (W && narrow !== resize.narrow) { resize.narrow = narrow; setView(view, true); }
}
new ResizeObserver(resize).observe(stage);

// Bring a list item into view by scrolling ONLY its own scrollable box, never the page
// (scrollIntoView would yank the whole page down on phones, where the list sits below the 3D view).
function scrollInside(el, smooth) {
  if (!el) return;
  for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
    const oy = getComputedStyle(p).overflowY;
    if ((oy === 'auto' || oy === 'scroll') && p.scrollHeight > p.clientHeight + 1) {
      const er = el.getBoundingClientRect(), pr = p.getBoundingClientRect();
      let d = 0;
      if (er.top < pr.top) d = er.top - pr.top - 6; else if (er.bottom > pr.bottom) d = er.bottom - pr.bottom + 6;
      if (d) p.scrollBy({ top: d, behavior: smooth ? 'smooth' : 'auto' });
      return;
    }
  }
}

// ── Main loop ──────────────────────────────────────────────────────────────
let last = performance.now(), frame = 0;
const aim = { y: 0, p: 0 };
// ── Adaptive quality: keep the frame rate up on weak phones / laptops ───────
const PR_MAX = Math.min(devicePixelRatio, COARSE ? 2 : 1.75);
const perf = { acc: 0, n: 0, pr: PR_MAX, settled: 0 };
function adapt(dtRaw) {
  if (document.hidden || dtRaw > 250) return;          // tab switches are not slowness
  perf.acc += dtRaw; perf.n++;
  if (perf.n < 60) return;
  const avg = perf.acc / perf.n; perf.acc = perf.n = 0;
  if (avg > 38 && (useAO || perf.pr > 1)) {            // < ~26 fps: AO first, then resolution
    if (useAO) useAO = false; else perf.pr = Math.max(1, perf.pr - 0.25);
    renderer.setPixelRatio(perf.pr); resize(); perf.settled = 0;
  } else if (avg < 17 && perf.pr < PR_MAX && ++perf.settled > 3) {
    perf.pr = Math.min(PR_MAX, perf.pr + 0.25); renderer.setPixelRatio(perf.pr); resize(); perf.settled = 0;
  }
}
// GPU reset (mobile background tabs, driver hiccups): reload cleanly instead of a black canvas
renderer.domElement.addEventListener('webglcontextlost', e => { e.preventDefault(); toast('הגרפיקה אופסה. טוען מחדש…', 3000); setTimeout(() => location.reload(), 1200); });

function loop(now) {
  requestAnimationFrame(loop);
  if (!stageOn && frame > 2) { last = now; return; }
  adapt(now - last);
  const realDt = Math.min(50, now - last); last = now; frame++;
  let simDt = 0;
  if (sim.ctx && sim.playing) {
    const t0 = sim.t;
    let t1 = t0 + realDt * rateAt(t0);
    if (t1 >= sim.tl.end) t1 = sim.tl.end;
    for (let i = 0; i < sim.evs.length; i++) {
      const ev = sim.evs[i];
      if (ev.t > t0 && ev.t <= t1 && !sim.fired.has(i)) {
        sim.fired.add(i);
        W.pose(ev.t, sim.ctx); W.setMagOut(st.magOut); scene.updateMatrixWorld(true);
        handleEvent(ev);
      }
    }
    sim.t = t1; simDt = t1 - t0;
    if (t1 >= sim.tl.end) { if (!sim.done) endCycle(); else { sim.playing = false; setPlayUI(); } }
  } else if (!sim.ctx || sim.done) simDt = sim.playing || !sim.ctx || sim.done ? realDt * idleRate() : 0;
  if (sim.ctx && !sim.playing && !sim.done) simDt = 0;
  simClock += simDt;

  if (springBack) stepSpring(now);
  if (W.labelAnchors && W.explode !== explodeTo) W.explode = explodeTo > W.explode ? Math.min(explodeTo, W.explode + realDt / 900) : Math.max(explodeTo, W.explode - realDt / 700);
  const ctx = manualOn ? { mode: 'manual', magOut: st.magOut } : sim.ctx ? { ...sim.ctx, magOut: st.magOut } : { ...restCtx(), magOut: st.magOut };
  const tNow = sim.ctx ? sim.t : 0;
  W.setMagOut(st.magOut);
  const r = W.pose(tNow, ctx);

  // aim (range) + muzzle flip (sum of recent shots); rotation about the grip
  let flip = 0;
  if (recoilOn) for (const t0 of recoils) { const u = (simClock - t0) / 22; if (u > 0) flip += W.flip * u * Math.exp(1 - u); }
  recoils = recoils.filter(t0 => simClock - t0 < 600);
  if (view === 'range') { aim.y += (-ndc.x * 0.045 - aim.y) * 0.15; aim.p += (ndc.y * 0.03 - aim.p) * 0.15; }
  else { aim.y = aim.p = 0; }
  mount.rotation.set(0, aim.y, aim.p + flip);
  mount.position.set(W.grip.x - flip * (W.kind === 'rifle' ? 40 : 60), W.grip.y, W.grip.z);

  fx.update(simDt, realDt);
  if (view !== 'range') controls.update();
  // camera shake after a real-time shot
  let shook = null;
  if (shake > 0.02) {
    shook = camera.position.clone();
    camera.position.x += (Math.random() - .5) * shake; camera.position.y += (Math.random() - .5) * shake;
    shake *= Math.pow(0.82, realDt / 16);
  }
  gtao.enabled = useAO && renderMode !== 'xray' && view !== 'range';
  composer.render();
  if (shook) camera.position.copy(shook);
  updateLabels(); updateCoach();

  // ── HUD / telemetry
  const active = sim.ctx && sim.ctx.mode === 'fire';
  const t = active ? sim.t : null;
  const unit = Math.abs(tNow) < 2 ? 'µs' : 'ms';
  $('#tval').textContent = sim.ctx ? (unit === 'µs' ? (tNow * 1000).toFixed(0) : tNow.toFixed(2)) : '—';
  $('#tunit').textContent = unit;
  const rv = sim.ctx ? rateAt(sim.t) : idleRate();
  $('#rate').textContent = !sim.playing && sim.ctx && !sim.done ? 'PAUSED' : rv >= 1 ? 'REAL TIME' : `×1/${Math.round(1 / rv).toLocaleString()}`;
  if (sim.ctx && !scrubbing) scrub.value = Math.round((sim.t - sim.tl.start) / (sim.tl.end - sim.tl.start) * 1000);
  let p = 0, v = 0, bx = 0;
  if (active && t >= 0) {
    p = W.ball.pressure(t);
    const b = W.ball.bullet(t); v = b.v; bx = Math.min(b.x, W.targetDist);
  }
  $('#rP').textContent = p.toFixed(0);
  $('#rV').textContent = v.toFixed(0);
  $('#rX').textContent = bx < 1000 ? bx.toFixed(1) : (bx / 1000).toFixed(2) + 'k';
  $('#rS').textContent = (r?.s ?? 0).toFixed(1);
  if (manualOn) $('#rate').textContent = 'HANDS-ON';
  if (frame % 2 === 0) {
    const pmax = W.ball.tExit * 2.4;
    $('#cPmax').textContent = pmax.toFixed(1);
    drawChart($('#cP'), pmax, W.ball.peak * 1.15, W.ball.pressure, t, css('--hot'), 'rgba(185,58,10,.18)');
    drawChart($('#cS'), W.cycleEnd + 3, W.slideMax * 1.12, W.slideS, t, css('--acc'), 'rgba(138,79,12,.15)');
  }
  // phase highlight
  let pi = -1;
  if (active) W.phases.forEach((ph, i) => { if (t >= ph.t0 && t < ph.t1) pi = i; });
  if (pi !== loop.pi) {
    loop.pi = pi;
    $$('#tab-cycle .ph').forEach((el, i) => el.classList.toggle('on', i === pi));
    if (pi >= 0) { const el = $$('#tab-cycle .ph')[pi]; scrollInside(el); }
    $('#phasebig').innerHTML = pi >= 0 ? `<small>${String(pi + 1).padStart(2, '0')} / ${W.phases.length}</small><b>${W.phases[pi].title}</b>` : '';
  }
}

// ── Boot ───────────────────────────────────────────────────────────────────
selectWeapon('pistol');
setRender('normal');
resize();
requestAnimationFrame(t => { last = t; loop(t); setTimeout(() => $('#loading').classList.add('off'), 250); });
window.__lab = { perf, get useAO() { return useAO; }, doAction, toggleExplode, setFinish, setImmersive, dismissCoach, get manualOn() { return manualOn; }, composer, gtao, set useAO(v) { useAO = v; }, toScreen: (v) => toScreen(v, cv.getBoundingClientRect()), dropMag, releaseSlide,
  sim, weapons, get W() { return W; }, get st() { return st; }, setRender, selectWeapon, pullTrigger, releaseTrigger, reload, setView, camera, controls, fx, scene, renderer, xr,
  setT: (t) => { if (sim.ctx) { sim.t = t; sim.playing = false; } }, set speed(v) { speedSel = v; } };
