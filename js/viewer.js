// Real-model viewer for the field-guide catalog: GLB (meshopt + webp) models,
// part highlight, animated field strip / assembly, x-ray ghost, clip playback.
import * as THREE from '../vendor/three.module.min.js';
import { OrbitControls } from '../vendor/jsm/controls/OrbitControls.js';
import { GLTFLoader } from '../vendor/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from '../vendor/jsm/libs/meshopt_decoder.module.js';
import { EffectComposer } from '../vendor/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from '../vendor/jsm/postprocessing/RenderPass.js';
import { GTAOPass } from '../vendor/jsm/postprocessing/GTAOPass.js';
import { OutputPass } from '../vendor/jsm/postprocessing/OutputPass.js';
import { studioEnvironment } from './materials.js';

// 360° photographed backdrops (Poly Haven, CC0). exp = exposure, sun = key-light strength/direction for the shadow
export const BACKDROPS = {
  studio:   { n: 'סטודיו' },
  photo:    { n: 'סטודיו צילום', f: 'hdri/brown_photostudio_02_2k.hdr', exp: 1.45, sun: [1.6, [-0.6, 2.8, 0.9]], cam: 1.1 },
  workshop: { n: 'סדנה', f: 'hdri/empty_workshop_2k.hdr', exp: 1.5, sun: [1.3, [0.8, 2.6, 0.6]], cam: 1.2 },
  desert:   { n: 'מדבר', f: 'hdri/goegap_2k.hdr', exp: 0.95, sun: [3.0, [1.6, 2.4, -1.0]], cam: 1.0 },
};
const COARSE = matchMedia('(pointer: coarse)').matches;

const ease = t => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
const clamp01 = t => Math.max(0, Math.min(1, t));

// Fresnel "x-ray film" ghost: bright at grazing angles, almost clear face-on
function ghostMaterial(color, strength = 1) {
  return new THREE.ShaderMaterial({
    uniforms: { uColor: { value: new THREE.Color(color) }, uK: { value: strength } },
    vertexShader: `varying vec3 vN; varying vec3 vV;
      void main(){ vec4 mv = modelViewMatrix * vec4(position,1.0); vN = normalize(normalMatrix*normal); vV = normalize(-mv.xyz); gl_Position = projectionMatrix*mv; }`,
    fragmentShader: `uniform vec3 uColor; uniform float uK; varying vec3 vN; varying vec3 vV;
      void main(){ float f = pow(1.0 - abs(dot(normalize(vN), normalize(vV))), 2.2); gl_FragColor = vec4(uColor*(0.25+1.6*f)*uK, (0.05+0.75*f)*uK); }`,
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
  });
}

export function createViewer(host, { onPick, onStep, onState } = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping; renderer.toneMappingExposure = 1.18;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.VSMShadowMap;
  const ANISO = renderer.capabilities.getMaxAnisotropy();
  host.prepend(renderer.domElement);
  renderer.domElement.style.touchAction = 'none';

  const scene = new THREE.Scene();
  const studioEnv = studioEnvironment(renderer);
  // studio backdrop drawn in WebGL (not CSS) so the AO pass has an opaque frame to work on
  const dark = matchMedia('(prefers-color-scheme: dark)').matches;
  const studioBg = (() => {
    const c = document.createElement('canvas'); c.width = 4; c.height = 512; const g = c.getContext('2d');
    const gr = g.createLinearGradient(0, 0, 0, 512);
    (dark ? [[0, '#3a3022'], [0.6, '#241d14'], [1, '#15110b']] : [[0, '#f1e7cd'], [0.62, '#ddcba4'], [1, '#c4ad7f']]).forEach(([o, col]) => gr.addColorStop(o, col));
    g.fillStyle = gr; g.fillRect(0, 0, 4, 512);
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
  })();
  // photo-studio reflections (soft boxes + strip lights): long crisp highlights on steel instead of flat grey
  scene.environment = studioEnv;
  scene.environmentIntensity = 1.45;
  scene.background = studioBg;
  // key light casts a real soft shadow on the floor; the rig turns with the model view, not the camera
  const key = new THREE.DirectionalLight(0xfff1dc, 2.2); key.position.set(-0.9, 2.2, 1.1);
  key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.radius = 10; key.shadow.blurSamples = 16;
  key.shadow.bias = -0.0004; key.shadow.normalBias = 0.004;
  Object.assign(key.shadow.camera, { left: -0.8, right: 0.8, top: 0.8, bottom: -0.8, near: 0.5, far: 5 });
  scene.add(key, key.target);
  const rim = new THREE.DirectionalLight(0xcfe2ff, 1.1); rim.position.set(1.6, 0.9, -1.8); scene.add(rim);
  const fill = new THREE.HemisphereLight(0xfff6e8, 0x5a4a36, 0.6); scene.add(fill);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(400, 400), new THREE.ShadowMaterial({ color: 0x2a1d0c, opacity: 0.34 }));
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);

  // soft contact shadow
  const sc = document.createElement('canvas'); sc.width = sc.height = 128;
  { const g = sc.getContext('2d'), gr = g.createRadialGradient(64, 64, 4, 64, 64, 64);
    gr.addColorStop(0, 'rgba(30,22,10,.55)'); gr.addColorStop(1, 'rgba(30,22,10,0)'); g.fillStyle = gr; g.fillRect(0, 0, 128, 128); }
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(sc), transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2; scene.add(shadow);

  const camera = new THREE.PerspectiveCamera(32, 1, 0.03, 600);
  // contact shading (GTAO) on desktops; phones skip it, and it drops out if frames get slow
  let useAO = !COARSE;
  const rt = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 });
  const composer = new EffectComposer(renderer, rt);
  composer.addPass(new RenderPass(scene, camera));
  const gtao = new GTAOPass(scene, camera, 4, 4);
  gtao.updateGtaoMaterial({ radius: 0.045, distanceExponent: 1.6, thickness: 0.03, scale: 1.15, samples: 16 });
  gtao.blendIntensity = 0.9;
  composer.addPass(gtao); composer.addPass(new OutputPass());
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.dampingFactor = 0.08; controls.minDistance = 0.35; controls.maxDistance = 4;
  controls.autoRotate = true; controls.autoRotateSpeed = 0.9; controls.enablePan = true;
  let touched = false;
  controls.addEventListener('start', () => { controls.autoRotate = false; touched = true; dirty = true; });
  controls.addEventListener('change', () => { dirty = true; });

  const loader = new GLTFLoader(); loader.setMeshoptDecoder(MeshoptDecoder);
  const cache = new Map();
  const loadGLB = url => {
    if (!cache.has(url)) cache.set(url, loader.loadAsync(url).catch(e => { cache.delete(url); throw e; }));
    return cache.get(url);
  };

  const ghost = ghostMaterial(0x7fd6ff), ghostDim = ghostMaterial(0x7fd6ff, 0.45);

  const pmrem = new THREE.PMREMGenerator(renderer);
  const hdrCache = new Map();
  let backdrop = 'studio', sky = null, bgToken = 0;
  async function loadHDR(url) {
    if (!hdrCache.has(url)) hdrCache.set(url, (async () => {
      const { HDRLoader } = await import('../vendor/jsm/loaders/HDRLoader.js');
      const tex = await new HDRLoader().loadAsync(url);
      tex.mapping = THREE.EquirectangularReflectionMapping;
      return { tex, env: pmrem.fromEquirectangular(tex).texture };
    })().catch(e => { hdrCache.delete(url); throw e; }));
    return hdrCache.get(url);
  }
  // put the photographed floor exactly under the weapon, at real-world scale (unit = weapon length)
  async function placeSky() {
    if (sky) { scene.remove(sky); sky.geometry.dispose(); sky.material.dispose(); sky = null; }
    const B = BACKDROPS[backdrop];
    if (!B.f || !cur) return;
    const h = await loadHDR(B.f);
    const L = cur.cfg.realLen || 0.6, height = (B.cam || 1.2) / L;
    const { GroundedSkybox } = await import('../vendor/jsm/objects/GroundedSkybox.js');
    if (sky) return;
    sky = new GroundedSkybox(h.tex, height, height * 9, 96);
    sky.position.y = floor.position.y + height - 0.004;   // just under the shadow catcher: no z-fighting
    scene.add(sky);
  }
  async function setBackdrop(name, { quiet } = {}) {
    const B = BACKDROPS[name] || BACKDROPS.studio, my = ++bgToken;
    backdrop = name in BACKDROPS ? name : 'studio';
    if (B.f) {
      if (!quiet) onState?.('bg-loading');
      let h;
      try { h = await loadHDR(B.f); } catch (e) { if (my === bgToken) { onState?.('bg-error'); setBackdrop('studio', { quiet: true }); } throw e; }
      if (my !== bgToken) return;
      scene.environment = h.env; scene.environmentIntensity = 1;
      renderer.toneMappingExposure = B.exp;
      key.intensity = B.sun[0]; baseKey = B.sun[1]; rim.visible = false; fill.intensity = 0.15;
      floor.material.opacity = 0.5;
    } else {
      scene.environment = studioEnv; scene.environmentIntensity = 1.45;
      renderer.toneMappingExposure = 1.18; key.intensity = 2.2; baseKey = [-0.6, 2.8, 0.9];
      rim.visible = true; fill.intensity = 0.6; floor.material.opacity = 0.34;
    }
    placeKey(); await placeSky();
    applyBackground(); dirty = true; onState?.('bg-ready', backdrop);
  }
  let baseKey = [-0.6, 2.8, 0.9];
  function placeKey() {
    const y = floor.position.y;
    key.target.position.set(0, y, 0); key.position.set(baseKey[0], y + baseKey[1], baseKey[2]);
  }
  function applyBackground() {
    const xr = mode === 'xray';
    scene.background = xr ? null : BACKDROPS[backdrop].f ? null : studioBg;   // HDR modes: the skybox mesh is the backdrop
    if (sky) sky.visible = !xr;
    shadow.visible = !xr && !BACKDROPS[backdrop].f;
    floor.visible = !xr;
  }
  let cur = null, mode = 'normal', sel = -1, dirty = true, token = 0;
  let explode = 0, explodeTo = 0, mixer = null, action = null;
  let lastT = performance.now(), slow = 0;

  function partOf(obj, root, parts) {
    for (let o = obj; o && o !== root; o = o.parent)
      for (let i = 0; i < parts.length; i++) if (parts[i].rx.test(o.name)) return i;
    return -1;
  }

  async function load(cfg) {
    const my = ++token;
    onState?.('loading');
    let gltf;
    try { gltf = await loadGLB(cfg.f); } catch (e) { if (my === token) onState?.('error'); throw e; }
    if (my !== token) return;
    if (cur) { scene.remove(cur.pivot); mixer?.stopAllAction(); mixer = null; action = null; }
    const model = (cfg.anims ? (await import('../vendor/jsm/utils/SkeletonUtils.js')).clone(gltf.scene) : gltf.scene.clone(true));
    if (my !== token) return;
    const hide = cfg.hide ? new RegExp(cfg.hide) : null, show = cfg.show ? new RegExp(cfg.show) : null;
    const animOnly = cfg.animOnly ? new RegExp(cfg.animOnly) : null;
    const parts = (cfg.parts || []).map(p => ({ ...p, rx: new RegExp(p.re), meshes: [] }));
    const meshes = [], extra = [];
    model.traverse(o => {
      if (!o.isMesh) return;
      const names = []; for (let p = o; p && p !== model; p = p.parent) names.push(p.name);
            const any = rx => names.some(n => rx.test(n));
      if ((hide && any(hide)) || (show && !any(show))) { o.visible = false; return; }
      if (animOnly && any(animOnly)) { o.visible = false; extra.push(o); return; }
      o.userData.mat = o.material; o.frustumCulled = !o.isSkinnedMesh;
      o.castShadow = true;
      for (const m of [].concat(o.material)) {
        // sharp textures at grazing angles, and keep scan-model metal from looking like plastic
        for (const k of ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'emissiveMap']) if (m[k]) m[k].anisotropy = ANISO;
        if (m.isMeshStandardMaterial) m.envMapIntensity = 1;
      }
      const pi = partOf(o, model, parts); o.userData.part = pi;
      if (pi >= 0) parts[pi].meshes.push(o);
      meshes.push(o);
    });
    // orient: muzzle toward +X, then normalise to unit length and sit on the floor
    const pivot = new THREE.Group(), orient = new THREE.Group();
    orient.add(model); pivot.add(orient);
    orient.rotation.set(cfg.rx || 0, cfg.ry || 0, cfg.rz || 0);
    // field strip driven by the model's own keyframes (AK): pose the assembled frame before measuring
    let stripMixer = null;
    if (cfg.stripAnim && gltf.animations.length) {
      stripMixer = new THREE.AnimationMixer(model);
      gltf.animations.forEach(c => { const a = stripMixer.clipAction(c); a.setLoop(THREE.LoopOnce, 1); a.clampWhenFinished = true; a.play(); });
      stripMixer.setTime(cfg.stripAnim[0]);
    }
    pivot.updateMatrixWorld(true);
    const box = new THREE.Box3(); meshes.forEach(m => m.visible && box.expandByObject(m));
    const size = box.getSize(new THREE.Vector3()), s = 1 / Math.max(size.x, size.y, size.z);
    orient.scale.setScalar(s);
    orient.position.copy(box.getCenter(new THREE.Vector3()).multiplyScalar(-s));
    pivot.updateMatrixWorld(true);
    const box2 = new THREE.Box3(); meshes.forEach(m => m.visible && box2.expandByObject(m));
    const sz = box2.getSize(new THREE.Vector3());
    shadow.position.y = box2.min.y - 0.004; shadow.scale.set(sz.x * 1.5, sz.z * 3 + 0.3, 1);
    floor.position.y = box2.min.y - 0.002;
    scene.add(pivot);
    // explode offsets: world-space vector (unit = model length) → each mesh's parent space
    const m3 = new THREE.Matrix3();
    let order = 0;
    parts.forEach((p, i) => { p.idx = i; p.order = p.ex ? order++ : -1; });
    parts.forEach(p => p.meshes.forEach(m => {
      m.userData.base = m.position.clone();
      m3.setFromMatrix4(new THREE.Matrix4().copy(m.parent.matrixWorld).invert());
      const toLocal = v => new THREE.Vector3(...(v || [0, 0, 0])).applyMatrix3(m3);
      m.userData.off = toLocal(p.ex); m.userData.offF = parts.map(q => toLocal(q.ex));
    }));
    if (cfg.anims && !cfg.stripAnim && gltf.animations.length) mixer = new THREE.AnimationMixer(model);
    cur = { cfg, pivot, model, meshes, parts, extra, clips: cfg.stripAnim ? [] : gltf.animations, h: sz.y, stripMixer,
      steps: cfg.stripAnim ? (cfg.steps || []).length : parts.filter(p => p.ex).length };
    sel = -1; explode = explodeTo = 0; touched = false;
    applyMaterials();
    placeKey(); placeSky().then(() => { applyBackground(); dirty = true; }).catch(() => {});
    frame(cfg.view);
    controls.autoRotate = !matchMedia('(prefers-reduced-motion: reduce)').matches;
    dirty = true; onState?.('ready', cur);
    return cur;
  }

  function frame(view) {
    const [az, el, d] = view || [0.35, 0.28, 1.55];
    // portrait phones: back off until the whole length fits the width
    const r = Math.max(d * (cur && cur.h > 0.45 ? 1.15 : 1), 2.0 / camera.aspect);
    camera.position.set(Math.sin(az) * Math.cos(el) * r, Math.sin(el) * r, Math.cos(az) * Math.cos(el) * r);
    controls.target.set(0, 0, 0); controls.update(); dirty = true;
  }

  function applyMaterials() {
    if (!cur) return;
    const xr = mode === 'xray';
    applyBackground();
    for (const m of cur.meshes) {
      const p = m.userData.part, isSel = sel >= 0 && p === sel;
      if (isSel) m.material = m.userData.mat;
      else if (xr) m.material = sel >= 0 ? ghostDim : ghost;
      else m.material = sel >= 0 ? ghostDim : m.userData.mat;
      m.renderOrder = isSel ? 1 : 0;
    }
    dirty = true;
  }

  function applyExplode() {
    if (!cur) return;
    const N = cur.steps;
    if (cur.stripMixer) {
      const [a, b] = cur.cfg.stripAnim; cur.stripMixer.setTime(a + (b - a) * explode);
    } else {
      // parts with an offset come off one after another; `follow` rides along with the part it sits in
      const tOf = i => ease(clamp01(explode * N - cur.parts[i].order));
      cur.parts.forEach(p => p.meshes.forEach(m => {
        m.position.copy(m.userData.base);
        for (let q = p, guard = 0; q && guard < 4; q = cur.parts[q.follow], guard++)
          if (q.ex) m.position.addScaledVector(q === p ? m.userData.off : m.userData.offF[q.idx], tOf(q.idx));
      }));
    }
    if (N) onStep?.(explode >= 1 ? N - 1 : Math.min(N - 1, Math.floor(explode * N)), explode, explodeTo);
  }

  function setExplode(target) {
    if (!cur || !cur.steps) return;
    if (action) stopClip();
    explodeTo = target; dirty = true;
  }

  function playClip(name) {
    if (!cur || !mixer) return;
    explode = explodeTo = 0; applyExplode();
    mixer.stopAllAction();
    const clips = name === '*' ? cur.clips : cur.clips.filter(c => c.name === name);
    cur.extra.forEach(o => o.visible = true);
    let longest = 0;
    clips.forEach(c => { const a = mixer.clipAction(c); a.reset(); a.setLoop(THREE.LoopOnce, 1); a.clampWhenFinished = true; a.play(); longest = Math.max(longest, c.duration); action = a; });
    controls.autoRotate = false;
    clearTimeout(playClip.t);
    playClip.t = setTimeout(stopClip, longest * 1000 + 900);
  }
  function stopClip() {
    if (!mixer) return;
    clearTimeout(playClip.t);
    mixer.stopAllAction(); action = null;
    cur?.extra.forEach(o => o.visible = false);
    dirty = true; onState?.('clipEnd');
  }

  // tap a part to select it
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  let down = null;
  renderer.domElement.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener('pointerup', e => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6 || !cur) return;
    const r = renderer.domElement.getBoundingClientRect();
    ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObjects(cur.meshes.filter(m => m.visible), false)[0];
    const p = hit ? hit.object.userData.part : -1;
    select(p === sel ? -1 : p); onPick?.(sel);
  });

  function select(i) { sel = i; applyMaterials(); }
  function setMode(m) { mode = m; applyMaterials(); }

  function resize() {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); dirty = true;
    composer.setPixelRatio(renderer.getPixelRatio()); composer.setSize(w, h);
    if (cur && !touched) frame(cur.cfg.view);
  }
  new ResizeObserver(resize).observe(host); resize();

  let visible = true;
  new IntersectionObserver(es => { visible = es[0].isIntersecting; }).observe(host);
  function loop() {
    requestAnimationFrame(loop);
    const now = performance.now(), dt = Math.min(0.05, (now - lastT) / 1000); lastT = now;
    if (!visible || document.hidden) return;
    if (explode !== explodeTo) {
      const N = Math.max(1, cur?.steps || 1), sp = dt / (cur?.cfg.stripTime || 0.55 * N);
      const k0 = 1 + 0.6 * ease(explode);
      explode = explodeTo > explode ? Math.min(explodeTo, explode + sp) : Math.max(explodeTo, explode - sp);
      // dolly out while the parts spread, back in when they return (keeps any user zoom)
      if (!cur.stripMixer) {
        camera.position.sub(controls.target).multiplyScalar((1 + 0.6 * ease(explode)) / k0).add(controls.target);
        // and pan toward where the parts went (up and toward the muzzle)
        const pan = new THREE.Vector3(...(cur.cfg.exPan || [0.14, 0.12, 0])).multiplyScalar(ease(explode) - (k0 - 1) / 0.6);
        camera.position.add(pan); controls.target.add(pan);
      }
      applyExplode(); dirty = true;
    }
    if (mixer && action) { mixer.update(dt); dirty = true; }
    if (controls.autoRotate) dirty = true;
    controls.update();
    if (dirty) {
      const t0 = performance.now();
      if (useAO && mode !== 'xray') composer.render(); else renderer.render(scene, camera);
      dirty = false;
      // slow GPU: a few long frames in a row turn the AO off for good
      if (useAO && mode !== 'xray') { slow = performance.now() - t0 > 45 ? slow + 1 : 0; if (slow > 8) useAO = false; }
    }
  }
  loop();

  return {
    load, select, setMode, setExplode, playClip, stopClip, frame: () => frame(cur?.cfg.view), setBackdrop,
    get backdrop() { return backdrop; }, get useAO() { return useAO; }, set useAO(v) { useAO = v; dirty = true; },
    get explode() { return explode; }, get explodeTo() { return explodeTo; }, get cur() { return cur; },
    snapshot() { renderer.render(scene, camera); return renderer.domElement.toDataURL('image/png'); },
    renderer, camera, controls,
  };
}
