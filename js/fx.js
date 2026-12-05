import * as THREE from '../vendor/three.module.min.js';

// All motion here runs on the *simulation* clock (ms) so slow-motion stays physically
// consistent: velocities in m/s are numerically equal to mm/ms, g = 0.00981 mm/ms².
const G = 0.00981;

function radialTex(stops, size = 128) {
  const c = document.createElement('canvas'); c.width = c.height = size;
  const g = c.getContext('2d'), r = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  for (const [o, col] of stops) r.addColorStop(o, col);
  g.fillStyle = r; g.fillRect(0, 0, size, size);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}
function flameTex() {
  const w = 256, h = 64, c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d');
  const lg = g.createLinearGradient(0, 0, w, 0);
  lg.addColorStop(0, 'rgba(255,255,230,1)'); lg.addColorStop(0.25, 'rgba(255,210,120,0.95)');
  lg.addColorStop(0.6, 'rgba(255,120,30,0.55)'); lg.addColorStop(1, 'rgba(255,60,0,0)');
  g.fillStyle = lg;
  g.beginPath(); g.moveTo(0, h / 2 - 10);
  for (let x = 0; x <= w; x += 8) g.lineTo(x, h / 2 - 10 - Math.sin(x / w * Math.PI) * 18 - Math.random() * 4);
  for (let x = w; x >= 0; x -= 8) g.lineTo(x, h / 2 + 10 + Math.sin(x / w * Math.PI) * 18 + Math.random() * 4);
  g.closePath(); g.filter = 'blur(3px)'; g.fill();
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

export class FX {
  constructor(scene) {
    this.scene = scene;
    this.root = new THREE.Group(); scene.add(this.root);
    this.smoke = []; this.casings = []; this.bullets = []; this.sparks = [];
    this.smokeTex = radialTex([[0, 'rgba(255,255,255,0.55)'], [0.5, 'rgba(255,255,255,0.18)'], [1, 'rgba(255,255,255,0)']]);
    this.glowTex = radialTex([[0, 'rgba(255,250,220,1)'], [0.2, 'rgba(255,200,90,0.9)'], [0.5, 'rgba(255,110,20,0.35)'], [1, 'rgba(255,60,0,0)']]);
    this.flameTex = flameTex();

    // muzzle flash: a glow sprite + crossed flame cards + a point light
    this.flash = new THREE.Group(); this.flash.visible = false; this.root.add(this.flash);
    const add = new THREE.MeshBasicMaterial({ map: this.flameTex, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide });
    for (let i = 0; i < 3; i++) {
      const p = new THREE.Mesh(new THREE.PlaneGeometry(1, 0.38), add); p.position.x = 0.5; p.rotation.x = i * Math.PI / 3; this.flash.add(p);
    }
    const star = new THREE.MeshBasicMaterial({ map: this.glowTex, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide });
    for (let i = 0; i < 4; i++) {   // side "petals" from a flash hider / muzzle blast
      const p = new THREE.Mesh(new THREE.PlaneGeometry(0.5, 0.12), star); p.position.set(0.06, 0, 0); p.rotation.set(i * Math.PI / 4, 0, 0);
      const q = new THREE.Group(); q.add(p); q.rotation.x = i * Math.PI / 2; p.position.set(0.05, 0.18, 0); p.rotation.set(0, 0, Math.PI / 2.4); this.flash.add(q);
    }
    this.flashGlow = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.glowTex, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true }));
    this.flash.add(this.flashGlow);
    this.light = new THREE.PointLight(0xffa040, 0, 1200, 1.6); this.root.add(this.light);
    this.flashUntil = -1; this.flashFrames = 0;

    this.casingMat = null;
    this.floorY = -140;
    this.target = null;
  }

  setFloor(y) { this.floorY = y; }

  muzzleFlash(pos, dir, scale = 1) {
    this.flash.position.copy(pos);
    this.flash.quaternion.setFromUnitVectors(new THREE.Vector3(1, 0, 0), dir);
    const L = 120 * scale;
    this.flash.scale.set(L, L * (0.8 + Math.random() * 0.4), L);
    this.flash.rotation.x += Math.random() * Math.PI;
    this.flashGlow.scale.set(0.9, 0.9, 1);
    this.flash.visible = true; this.flashAge = 0; this.flashFrames = 3;
    this.light.position.copy(pos).addScaledVector(dir, 30); this.light.intensity = 4e5 * scale;
    for (let i = 0; i < 26; i++) {
      const v = dir.clone().multiplyScalar(0.6 + Math.random() * 3.2).add(new THREE.Vector3((Math.random() - .5) * 1.2, (Math.random() - .5) * 1.2 + 0.25, (Math.random() - .5) * 1.2));
      this.puff(pos.clone().addScaledVector(dir, Math.random() * 30), v, 14 + Math.random() * 18, 0.42, 900 + Math.random() * 900);
    }
    for (let i = 0; i < 14; i++) {      // burning powder grains
      const v = dir.clone().multiplyScalar(4 + Math.random() * 10).add(new THREE.Vector3((Math.random() - .5) * 2.5, (Math.random() - .5) * 2.5, (Math.random() - .5) * 2.5));
      this.spark(pos.clone(), v);
    }
  }

  puff(pos, vel, size, alpha, life, color = 0xd8d2c6) {
    const m = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.smokeTex, color, transparent: true, depthWrite: false, opacity: 0 }));
    m.position.copy(pos); m.scale.setScalar(size); this.root.add(m);
    this.smoke.push({ m, vel, size, alpha, life, age: 0, spin: (Math.random() - .5) * 0.002 });
  }
  spark(pos, vel) {
    const m = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.glowTex, color: 0xffc060, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true }));
    m.position.copy(pos); m.scale.setScalar(5); this.root.add(m);
    this.sparks.push({ m, vel, age: 0, life: 6 + Math.random() * 10 });
  }

  // spent case: clone the case mesh from the weapon at its current world transform
  ejectCase(caseGroup, vel, { live = false } = {}) {
    let m;
    if (live) {   // a whole live round (manual ejection): clone the group, keep the bullet
      m = new THREE.Group();
      for (const o of [caseGroup.userData.parts.case, caseGroup.userData.parts.bullet]) {
        const c = new THREE.Mesh(o.geometry, o.userData.base || o.material); c.castShadow = true; c.position.copy(o.position); m.add(c);
      }
      caseGroup.updateWorldMatrix(true, true);
      caseGroup.matrixWorld.decompose(m.position, m.quaternion, m.scale);
      this.root.add(m);
      const w = new THREE.Vector3((Math.random() - .5) * 0.1, 0.12 + Math.random() * 0.1, (Math.random() - .5) * 0.3);
      this.casings.push({ m, vel, w, rest: false, age: 0 });
      if (this.casings.length > 40) { const o = this.casings.shift(); this.root.remove(o.m); }
      return;
    }
    const src = caseGroup.userData.parts.case;
    m = new THREE.Mesh(src.geometry, src.userData.base || src.material);
    m.castShadow = true;
    caseGroup.updateWorldMatrix(true, true);
    src.matrixWorld.decompose(m.position, m.quaternion, m.scale);
    this.root.add(m);
    const w = new THREE.Vector3((Math.random() - .5) * 0.2, 0.25 + Math.random() * 0.25, (Math.random() - .5) * 0.6);
    this.casings.push({ m, vel, w, rest: false, age: 0 });
    if (this.casings.length > 40) { const o = this.casings.shift(); this.root.remove(o.m); }
    // gas puff from the port
    for (let i = 0; i < 6; i++) this.puff(m.position.clone(), vel.clone().multiplyScalar(0.3).add(new THREE.Vector3(0, 0.3, 0)), 10 + Math.random() * 10, 0.25, 700);
  }

  // bullet in flight with a short glowing trace (visual only)
  launchBullet(geo, mat, pos, dir, v, dist, onHit) {
    const m = new THREE.Mesh(geo, mat); m.position.copy(pos);
    m.quaternion.setFromUnitVectors(new THREE.Vector3(1, 0, 0), dir); this.root.add(m);
    const trail = new THREE.Mesh(new THREE.CylinderGeometry(1.2, 0.2, 1, 6, 1, true).rotateZ(Math.PI / 2).translate(-0.5, 0, 0),
      new THREE.MeshBasicMaterial({ color: 0xffd9a0, transparent: true, opacity: 0.55, blending: THREE.AdditiveBlending, depthWrite: false }));
    m.add(trail);
    this.bullets.push({ m, trail, dir: dir.clone(), v, travelled: 0, dist, onHit, start: pos.clone() });
  }

  ventGas(pos, dir) {
    for (let i = 0; i < 8; i++) this.puff(pos.clone(), dir.clone().multiplyScalar(1 + Math.random() * 2).add(new THREE.Vector3(0, 0.4, 0)), 8 + Math.random() * 8, 0.3, 600, 0xcfc4e8);
  }

  update(simDt, realDt) {
    // flash: visible for ≥3 rendered frames even at real-time speed
    if (this.flash.visible) {
      this.flashAge += simDt; this.flashFrames--;
      const k = Math.max(0, 1 - this.flashAge / 1.2);
      if (this.flashFrames <= 0 && k <= 0) { this.flash.visible = false; this.light.intensity = 0; }
      else { const f = Math.max(k, this.flashFrames > 0 ? 0.6 : 0); this.flash.scale.multiplyScalar(1 + simDt * 0.3); this.flashGlow.material.opacity = f; this.flash.children.forEach(c => c.material && (c.material.opacity = f)); this.light.intensity *= 0.6 + 0.4 * f; }
    }
    const sd = Math.max(simDt, realDt * 0.06);   // smoke keeps drifting a little even in extreme slow-motion
    for (let i = this.smoke.length - 1; i >= 0; i--) {
      const p = this.smoke[i]; p.age += sd;
      const drag = Math.exp(-sd * 0.004);
      p.vel.multiplyScalar(drag); p.vel.y += 0.00004 * sd;
      p.m.position.addScaledVector(p.vel, sd);
      const u = p.age / p.life;
      p.m.scale.setScalar(p.size * (1 + u * 4));
      p.m.material.opacity = p.alpha * Math.min(1, u * 8) * (1 - u);
      p.m.material.rotation += p.spin * sd;
      if (u >= 1) { this.root.remove(p.m); p.m.material.dispose(); this.smoke.splice(i, 1); }
    }
    for (let i = this.sparks.length - 1; i >= 0; i--) {
      const p = this.sparks[i]; p.age += simDt; p.m.position.addScaledVector(p.vel, simDt);
      p.m.material.opacity = 1 - p.age / p.life;
      if (p.age > p.life) { this.root.remove(p.m); p.m.material.dispose(); this.sparks.splice(i, 1); }
    }
    for (const c of this.casings) {
      if (c.rest) continue;
      c.age += simDt;
      c.vel.y -= G * simDt;
      c.m.position.addScaledVector(c.vel, simDt);
      const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(c.w.x * simDt, c.w.y * simDt, c.w.z * simDt));
      c.m.quaternion.multiply(q);
      if (c.m.position.y < this.floorY + 5) {
        c.m.position.y = this.floorY + 5;
        if (Math.abs(c.vel.y) < 0.4) { c.vel.set(0, 0, 0); c.rest = true; const e = new THREE.Euler().setFromQuaternion(c.m.quaternion); c.m.rotation.set(Math.PI / 2 * Math.round(e.x / (Math.PI / 2)), e.y, 0); c.m.position.y = this.floorY + 5; if (this.onCaseLand) this.onCaseLand(); }
        else { c.vel.y *= -0.32; c.vel.x *= 0.6; c.vel.z *= 0.6; c.w.multiplyScalar(0.6); if (this.onCaseLand && Math.abs(c.vel.y) > 0.5) this.onCaseLand(); }
      }
    }
    for (let i = this.bullets.length - 1; i >= 0; i--) {
      const b = this.bullets[i];
      const step = b.v * simDt;
      b.travelled += step; b.m.position.addScaledVector(b.dir, step);
      b.trail.scale.set(Math.min(b.travelled, 60 + b.v * 0.25), 1, 1);
      if (b.travelled >= b.dist) {
        b.onHit && b.onHit(b.start.clone().addScaledVector(b.dir, b.dist));
        this.root.remove(b.m); this.bullets.splice(i, 1);
      }
    }
  }

  clearCasings() { for (const c of this.casings) this.root.remove(c.m); this.casings.length = 0; }
}

// ── Target with persistent hole texture ─────────────────────────────────────
export class Target {
  constructor(size = 600) {
    this.size = size;
    this.canvas = document.createElement('canvas'); this.canvas.width = this.canvas.height = 512;
    this.tex = new THREE.CanvasTexture(this.canvas); this.tex.colorSpace = THREE.SRGBColorSpace;
    this.group = new THREE.Group();
    const face = new THREE.Mesh(new THREE.PlaneGeometry(size, size), new THREE.MeshStandardMaterial({ map: this.tex, roughness: 0.95 }));
    face.rotation.y = -Math.PI / 2; face.receiveShadow = true; this.group.add(face);
    const wood = new THREE.MeshStandardMaterial({ color: 0x6b5435, roughness: 0.9 });
    for (const z of [-size / 2 - 15, size / 2 + 15]) { const p = new THREE.Mesh(new THREE.BoxGeometry(30, size * 2.2, 30), wood); p.position.set(10, -size * 0.6, z); p.castShadow = true; this.group.add(p); }
    this.hits = [];
    this.draw();
  }
  draw() {
    const g = this.canvas.getContext('2d'), S = 512, c = S / 2;
    g.fillStyle = '#e9dcc0'; g.fillRect(0, 0, S, S);
    const rings = [[1.0, '#e9dcc0'], [0.86, '#d8c6a0'], [0.72, '#e9dcc0'], [0.58, '#d8c6a0'], [0.44, '#2a2114'], [0.3, '#2a2114'], [0.16, '#b93a0a']];
    rings.forEach(([r, col], i) => { g.beginPath(); g.arc(c, c, r * c * 0.95, 0, Math.PI * 2); g.fillStyle = col; g.fill(); g.lineWidth = 2; g.strokeStyle = i >= 4 ? '#e9dcc0' : '#2a2114'; g.stroke(); });
    g.fillStyle = '#2a2114'; g.font = 'bold 18px monospace'; g.textAlign = 'center';
    [10, 9, 8, 7].forEach((n, i) => g.fillText(String(n === 10 ? 'X' : n), c, c - (0.16 + i * 0.14) * c * 0.95 + 20 + (i ? -10 : 0)));
    for (const h of this.hits) this.hole(g, h, h === this.hits[this.hits.length - 1]);
    this.tex.needsUpdate = true;
  }
  hole(g, h, last) {
    const S = 512, px = S / 2 + (h.u / this.size) * S, py = S / 2 - (h.v / this.size) * S;
    const r = Math.max(2.5, h.cal / this.size * S * 0.5);
    g.beginPath(); g.arc(px, py, r + 2.5, 0, Math.PI * 2); g.fillStyle = 'rgba(40,25,10,.35)'; g.fill();
    g.beginPath(); g.arc(px, py, r, 0, Math.PI * 2); g.fillStyle = '#0d0a06'; g.fill();
    if (last) { g.beginPath(); g.arc(px, py, r + 7, 0, Math.PI * 2); g.strokeStyle = '#fb7a2a'; g.lineWidth = 2; g.stroke(); }
  }
  // world point → local (u: horizontal +right, v: vertical)
  addHit(worldPos, cal) {
    const p = this.group.worldToLocal(worldPos.clone());
    const h = { u: -p.z, v: p.y, cal };
    this.hits.push(h); this.draw();
    const r = Math.hypot(h.u, h.v) / (this.size / 2 * 0.95);
    const score = r <= 0.16 ? 10 : r <= 0.3 ? 9 : r <= 0.44 ? 8 : r <= 0.58 ? 7 : r <= 0.72 ? 6 : r <= 0.86 ? 5 : r <= 1 ? 4 : 0;
    return { ...h, score };
  }
  clear() { this.hits.length = 0; this.draw(); }
}

// ── Procedural audio (no samples) ───────────────────────────────────────────
export class Audio {
  constructor() { this.ctx = null; this.on = true; }
  ensure() {
    if (this.ctx) return this.ctx;
    const AC = window.AudioContext || window.webkitAudioContext; if (!AC) return null;
    this.ctx = new AC();
    this.master = this.ctx.createGain(); this.master.gain.value = 0.7;
    this.comp = this.ctx.createDynamicsCompressor(); this.comp.threshold.value = -10; this.comp.ratio.value = 8;
    this.master.connect(this.comp).connect(this.ctx.destination);
    // short "indoor range" reverb
    const len = this.ctx.sampleRate * 1.4, ir = this.ctx.createBuffer(2, len, this.ctx.sampleRate);
    for (let ch = 0; ch < 2; ch++) { const d = ir.getChannelData(ch); for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 3.2); }
    this.verb = this.ctx.createConvolver(); this.verb.buffer = ir;
    this.verbGain = this.ctx.createGain(); this.verbGain.gain.value = 0.28;
    this.verb.connect(this.verbGain).connect(this.master);
    this.noise = this.ctx.createBuffer(1, this.ctx.sampleRate * 2, this.ctx.sampleRate);
    const d = this.noise.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    return this.ctx;
  }
  _noise(t, dur, f0, f1, q, gain, type = 'lowpass', rate = 1) {
    const c = this.ctx, src = c.createBufferSource(); src.buffer = this.noise; src.playbackRate.value = rate;
    const f = c.createBiquadFilter(); f.type = type; f.Q.value = q;
    f.frequency.setValueAtTime(f0, t); f.frequency.exponentialRampToValueAtTime(Math.max(40, f1), t + dur);
    const g = c.createGain(); g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(gain, t + 0.002); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    src.connect(f).connect(g); g.connect(this.master); g.connect(this.verb);
    src.start(t, Math.random()); src.stop(t + dur + 0.05);
  }
  shot(kind = 'pistol', slow = 1) {
    if (!this.on || !this.ensure()) return; const c = this.ctx, t = c.currentTime + 0.005;
    const s = slow < 0.2 ? 3.2 : 1;               // slow-motion: deeper, longer "cinematic" boom
    const rifle = kind === 'rifle';
    this._noise(t, (rifle ? 0.38 : 0.3) * s, rifle ? 9000 : 7000, 300, 0.7, 1.0, 'lowpass', 1 / s);
    this._noise(t, 0.05 * s, 3000, 1500, 1.2, 0.9, 'bandpass');
    const o = c.createOscillator(), g = c.createGain();
    o.frequency.setValueAtTime((rifle ? 120 : 95) / s, t); o.frequency.exponentialRampToValueAtTime(35 / s, t + 0.18 * s);
    g.gain.setValueAtTime(0.9, t); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.25 * s);
    o.connect(g).connect(this.master); o.start(t); o.stop(t + 0.3 * s);
  }
  click(level = 0.25, freq = 3500) {
    if (!this.on || !this.ensure()) return; const t = this.ctx.currentTime + 0.002;
    this._noise(t, 0.025, freq, freq * 0.6, 4, level, 'bandpass');
  }
  clank(level = 0.3) { this.click(level, 1800); }
  tink() {
    if (!this.on || !this.ensure()) return; const c = this.ctx, t = c.currentTime;
    for (const f of [3100, 4700, 6900]) { const o = c.createOscillator(), g = c.createGain(); o.frequency.value = f * (0.95 + Math.random() * 0.1); g.gain.setValueAtTime(0.06, t); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.18); o.connect(g).connect(this.master); o.start(t); o.stop(t + 0.2); }
  }
  hit() { if (!this.on || !this.ensure()) return; this._noise(this.ctx.currentTime + 0.003, 0.08, 1200, 400, 1, 0.35, 'lowpass'); }
}
