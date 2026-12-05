import * as THREE from 'three';
import { OrbitControls } from '../vendor/OrbitControls.js';
import { RoomEnvironment } from '../vendor/RoomEnvironment.js';
import { createMaterials, SYS } from './materials.js';
import { XRay } from './xray.js';
import { FX, Target, Audio } from './fx.js';
import { lathe, CART } from './geom.js';
import { createPistol } from './weapons/pistol.js';
import { createRifle } from './weapons/rifle.js';

const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

// ── Renderer / scene ────────────────────────────────────────────────────────
const stage = $('#stage');
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, logarithmicDepthBuffer: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
stage.prepend(renderer.domElement);

const scene = new THREE.Scene();
const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
const camera = new THREE.PerspectiveCamera(32, 1, 2, 90000);
camera.position.set(40, 40, 330);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true; controls.dampingFactor = 0.08; controls.minDistance = 60; controls.maxDistance = 4000;

scene.add(new THREE.HemisphereLight(0xfff3dc, 0x4a3a22, 0.55));
const key = new THREE.DirectionalLight(0xffffff, 2.2); key.position.set(300, 700, 500); key.castShadow = true;
key.shadow.mapSize.set(2048, 2048); Object.assign(key.shadow.camera, { left: -700, right: 700, top: 700, bottom: -700, near: 10, far: 3000 }); key.shadow.bias = -0.0005;
scene.add(key);
const rim = new THREE.DirectionalLight(0xffd9a0, 1.1); rim.position.set(-500, 200, -600); scene.add(rim);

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

const weapons = { pistol: createPistol(M, xr), rifle: createRifle(M, xr) };
const flyGeo = { pistol: lathe(CART.p9.bulletPts), rifle: lathe(CART.r556.bulletPts) };
const targets = { pistol: new Target(500), rifle: new Target(1000) };
const FLOOR = { pistol: -140, rifle: -185 };
const states = {};
for (const [k, w] of Object.entries(weapons)) states[k] = { mag: w.capacity, chambered: true, locked: false, dustOpen: false, auto: false, magOut: 0 };

const mount = new THREE.Group(); scene.add(mount);
let W, st, wid, target;
let view = 'studio', renderMode = 'normal';
let recoilOn = true;
const sim = { ctx: null, t: 0, tl: null, playing: true, done: true, fired: new Set(), evs: [] };
let simClock = 0, recoils = [], lastShot = null, triggerHeld = false, reloading = false;
let speedSel = 'smart';

// ── Time warp ("smart slow motion") ─────────────────────────────────────────
function rateAt(t) {
  if (speedSel !== 'smart') return +speedSel;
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
const idleRate = () => speedSel === 'smart' ? 0.08 : +speedSel;

// ── UI construction ─────────────────────────────────────────────────────────
const GUNS = [['pistol', 'אקדח 9 מ״מ', '9×19'], ['rifle', 'רובה M4', '5.56']];
$('#guns').innerHTML = GUNS.map(([k, n, c]) => `<button class="chip" data-w="${k}">${n}<i class="mono">${c}</i></button>`).join('');
$$('#guns .chip').forEach(b => b.onclick = () => selectWeapon(b.dataset.w));

function buildSide() {
  $('#title').textContent = W.title; $('#desc').textContent = W.desc;
  $('#hud').innerHTML = `${W.hud}<br><span style="opacity:.7">HOVER = PART · CLICK = ISOLATE</span>`;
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
  wid = k; W = weapons[k]; st = states[k]; target = targets[k];
  mount.clear(); mount.add(W.root);
  mount.position.copy(W.grip); W.root.position.copy(W.grip).negate();
  target.group.position.set(W.targetDist, 0, 0); scene.add(target.group);
  fx.clearCasings(); fx.setFloor(FLOOR[k]);
  shadowFloor.position.y = FLOOR[k]; ground.position.y = FLOOR[k];
  $$('#guns .chip').forEach(b => b.classList.toggle('on', b.dataset.w === k));
  sim.ctx = null; sim.done = true; lastShot = null; recoils = [];
  xr.setHighlight(null);
  buildSide(); setView(view, true); drawInset(); updateAmmo(); setupTicks();
}

function setView(v, reset) {
  view = v;
  $$('#segView button').forEach(b => b.classList.toggle('on', b.dataset.v === v));
  const range = v === 'range';
  ground.visible = range; shadowFloor.visible = !range;
  scene.fog = range ? new THREE.Fog(0xcdb98f, 3000, 60000) : null;
  controls.enabled = !range;
  if (range) {
    // shooter's eye behind the sights (sight line ≈ 20 mm above the bore on the pistol, ≈ 60 mm on the M4)
    camera.fov = W.id === 'rifle' ? 16 : 22;
    if (W.id === 'rifle') camera.position.set(-640, 54, 0); else camera.position.set(-720, 26, 0);
    controls.target.set(W.targetDist, W.id === 'rifle' ? 54 : 26, 0);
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
  renderer.toneMappingExposure = m === 'xray' ? 1.25 : 1.05;
  key.castShadow = m !== 'xray';
}
$$('#segRender button').forEach(b => b.onclick = () => setRender(b.dataset.m));

function isolate(k) {
  const next = xr.highlight === k ? null : k;
  xr.setHighlight(next);
  $$('#tab-parts .part').forEach(el => el.classList.toggle('on', el.dataset.k === next));
}

// ── Ammo HUD ───────────────────────────────────────────────────────────────
function updateAmmo() {
  const n = st.mag, cap = W.capacity;
  $('#ammo').innerHTML = `<b>${n}<span style="display:inline;font-size:16px"> + ${st.chambered ? 1 : 0}</span></b><span>${st.locked ? 'SLIDE/BOLT LOCKED · R' : st.auto && W.cyclicAuto ? 'AUTO' : 'SEMI'}</span><div class="pips">${Array.from({ length: cap }, (_, i) => `<i class="${i < n ? '' : 'x'}"></i>`).join('')}</div>`;
}
function toast(msg, ms = 1800) {
  const el = $('#toast'); el.textContent = msg; el.style.display = 'block';
  clearTimeout(toast.h); toast.h = setTimeout(() => el.style.display = 'none', ms);
}

// ── Cycle control ──────────────────────────────────────────────────────────
function restCtx() { return { mode: 'rest', mag: st.mag, chambered: st.chambered, locked: st.locked, dustOpen: st.dustOpen, auto: st.auto && W.cyclicAuto }; }

function startCycle(ctx) {
  sim.ctx = ctx; sim.tl = W.timeline(ctx); sim.t = sim.tl.start; sim.done = false; sim.playing = true;
  sim.fired = new Set(); sim.evs = W.events(ctx).sort((a, b) => a.t - b.t);
  setPlayUI(); setupTicks();
}

function pullTrigger() {
  if (reloading) return;
  audio.ensure();
  if (sim.ctx && !sim.done) return;
  if (st.locked || !st.chambered) {
    startCycle({ ...restCtx(), mode: 'dry' });
    toast(W.id === 'pistol' ? 'אין כדור בבית הבליעה, והמחלק פתוח. החלף מחסנית (R)' : 'אין כדור בבית הבליעה, והבריח פתוח. החלף מחסנית (R)');
    return;
  }
  const ctx = { mode: 'fire', mag: st.mag, chambered: true, feeds: st.mag > 0, lockBack: st.mag === 0, dustOpen: st.dustOpen, auto: st.auto && W.cyclicAuto, chain: false };
  lastShot = { ctx: { ...ctx }, state: { ...st } };
  startCycle(ctx);
}

function endCycle() {
  const c = sim.ctx; sim.done = true;
  if (c.mode === 'fire') {
    st.chambered = c.feeds; st.mag = c.feeds ? c.mag - 1 : 0; st.locked = !c.feeds; st.dustOpen = true;
  } else if (c.mode === 'release') { st.mag -= 1; st.chambered = true; st.locked = false; }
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
  if (reloading || (sim.ctx && !sim.done)) return;
  audio.ensure(); reloading = true; sim.ctx = null;
  const t0 = performance.now(), D = 420;
  audio.click(0.3, 1500);
  const step = () => {
    const u = (performance.now() - t0) / D;
    if (u < 1) st.magOut = u * u;
    else if (u < 1.35) { st.magOut = 1; if (st.mag !== W.capacity) { st.mag = W.capacity; updateAmmo(); } }
    else if (u < 2.35) st.magOut = 1 - (1 - Math.pow(1 - (u - 1.35), 2));
    else {
      st.magOut = 0; reloading = false; audio.clank(0.4); updateAmmo();
      if (st.locked) startCycle({ mode: 'release', mag: st.mag, chambered: false, dustOpen: st.dustOpen, auto: st.auto && W.cyclicAuto });
      return;
    }
    requestAnimationFrame(step);
  };
  step();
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
  const r = speedSel === 'smart' ? rateAt(sim.t) : +speedSel;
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
$('#speed').onchange = e => { speedSel = e.target.value; };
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
    case 'shot': audio.shot(W.id, rate); break;
    case 'muzzle': {
      const pos = W.muzzleWorld(new THREE.Vector3()), dir = W.boreDir(new THREE.Vector3());
      fx.muzzleFlash(pos, dir, W.id === 'rifle' ? 1.25 : 0.8);
      recoils.push(simClock);
      const sd = W.id === 'rifle' ? 0.00035 : 0.0011;
      const gauss = () => (Math.random() + Math.random() + Math.random() - 1.5) * 1.15;
      const d = dir.clone(); d.y += gauss() * sd; d.z += gauss() * sd; d.normalize();
      const dist = (W.targetDist - pos.x) / d.x;
      const cal = W.id === 'rifle' ? 5.7 : 9;
      fx.launchBullet(flyGeo[W.id], M.copper, pos, d, W.ball.vMuzzle, dist, p => {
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
    case 'gasvent': fx.ventGas(W.gasWorld(_v), _d.set(0, 0.2, 1)); break;
    case 'bufferhit': audio.clank(0.12); break;
    case 'battery': audio.clank(0.3); break;
    case 'lockback': audio.clank(0.35); toast(W.id === 'pistol' ? 'המחסנית ריקה. עצר המחלק השאיר את המחלק פתוח' : 'המחסנית ריקה. עצר הבריח השאיר את הבריח פתוח'); break;
    case 'reset': audio.click(0.2, 5200); break;
  }
}

// ── Picking (hover = name, click = isolate) ─────────────────────────────────
const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
let hoverPart = null, downAt = null;
renderer.domElement.addEventListener('pointermove', e => {
  const r = renderer.domElement.getBoundingClientRect();
  ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  pickAt(e.clientX - r.left, e.clientY - r.top);
});
renderer.domElement.addEventListener('pointerleave', () => { $('#tip').style.display = 'none'; hoverPart = null; ndc.set(0, 0); });
renderer.domElement.addEventListener('pointerdown', e => downAt = [e.clientX, e.clientY]);
renderer.domElement.addEventListener('pointerup', e => {
  if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 5) return;
  if (view === 'range') { triggerHeld = true; pullTrigger(); setTimeout(releaseTrigger, 120); return; }
  if (hoverPart) { isolate(hoverPart); $$('#tabs button')[1].click(); document.querySelector(`#tab-parts .part[data-k="${hoverPart}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
  else if (xr.highlight) isolate(xr.highlight);
});
function pickAt(x, y) {
  if (view === 'range') { $('#tip').style.display = 'none'; return; }
  ray.setFromCamera(ndc, camera);
  const hits = ray.intersectObject(W.root, true).filter(h => h.object.visible && h.object.userData.part && isVisible(h.object));
  const tip = $('#tip');
  if (!hits.length) { tip.style.display = 'none'; hoverPart = null; renderer.domElement.style.cursor = ''; return; }
  // in X-ray / cut prefer the innermost moving part over the ghost shell
  let h = hits[0];
  if (renderMode !== 'normal') h = hits.find(x => x.object.userData.xr !== 'shell') || h;
  const key = h.object.userData.part, p = W.parts.find(q => q.key === key);
  if (!p) return;
  hoverPart = key; renderer.domElement.style.cursor = 'pointer';
  tip.innerHTML = `<b>${p.name}</b><span style="opacity:.75">${SYS[p.sys].he}</span>`;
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
  renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
  const narrow = camera.aspect < 1.2;
  if (W && narrow !== resize.narrow) { resize.narrow = narrow; setView(view, true); }
}
new ResizeObserver(resize).observe(stage);

// ── Main loop ──────────────────────────────────────────────────────────────
let last = performance.now(), frame = 0;
const aim = { y: 0, p: 0 };
function loop(now) {
  requestAnimationFrame(loop);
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

  const ctx = sim.ctx || restCtx();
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
  mount.position.set(W.grip.x - flip * (W.id === 'rifle' ? 40 : 60), W.grip.y, W.grip.z);

  fx.update(simDt, realDt);
  if (view !== 'range') controls.update();
  renderer.render(scene, camera);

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
    if (pi >= 0) { const el = $$('#tab-cycle .ph')[pi]; el?.scrollIntoView({ block: 'nearest' }); }
    $('#phasebig').innerHTML = pi >= 0 ? `<small>${String(pi + 1).padStart(2, '0')} / ${W.phases.length}</small><b>${W.phases[pi].title}</b>` : '';
  }
}

// ── Boot ───────────────────────────────────────────────────────────────────
selectWeapon('pistol');
setRender('normal');
resize();
requestAnimationFrame(t => { last = t; loop(t); setTimeout(() => $('#loading').classList.add('off'), 250); });
window.__lab = { sim, weapons, get W() { return W; }, get st() { return st; }, setRender, selectWeapon, pullTrigger, releaseTrigger, reload, setView, camera, controls, fx, scene, renderer, xr,
  setT: (t) => { if (sim.ctx) { sim.t = t; sim.playing = false; } }, set speed(v) { speedSel = v; } };
