import * as THREE from '../../vendor/three.module.min.js';
import { GLTFLoader } from '../../vendor/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from '../../vendor/jsm/libs/meshopt_decoder.module.js';

// "Real skin": a photographed/scanned model laid over the procedural mechanism.
// Every scanned part is parented to the procedural part that moves the same way
// (slide, barrel, trigger, magazine, slide stop), so racking, firing, reloading,
// the exploded view, X-ray and the cutaway all keep working. The procedural
// exterior is hidden; the procedural internals (striker, springs, rounds, trigger
// bar) stay, because they are the ones that are animated.
//
// map rows: [node-name regex, target node ('root' = frame), part key, x-ray options]
export const SKINS = {
  pistol: {
    f: './models/pistols/g17.json', ry: Math.PI / 2,
    map: [
      [/^(01_Slide|15_Slide_Cover)/, 'slide', 'slide', { xr: 'shell', sys: 'lock', cut: true }],
      [/^16_Sights/, 'slide', 'sights', { sys: 'body' }],
      [/^11_Extractor/, 'slide', 'extractor', { sys: 'feed' }],
      [/^02_Barrel/, 'barrel', 'barrel', { xr: 'glass', sys: 'lock', cut: true }],
      [/^17_Frame/, 'root', 'frame', { xr: 'shell', sys: 'body', cut: true }],
      [/^(28_|29_|34_|35_)/, 'root', 'frame', { xr: 'shell', sys: 'body' }],
      [/^21_Slide_Lock$/, 'root', 'frame', { sys: 'lock' }],
      [/^19_Magazine_Catch/, 'root', 'magcatch', { sys: 'feed' }],
      [/^27_Slide_Stop/, 'slideStop', 'slidestop', { sys: 'lock' }],
      [/^26_Trigger_[abc]$/, 'trigger', 'trigger', { sys: 'fire' }],
      [/^(32_|33_)/, 'mag', 'mag', { xr: 'glass', sys: 'feed', cut: true }],
    ],
    // procedural meshes the scan replaces
    hide: o => {
      const d = o.userData, p = d.part;
      if (['slide', 'sights', 'extractor', 'barrel', 'frame', 'magcatch', 'slidestop'].includes(p)) return true;
      if (p === 'trigger') return d.sys !== 'spring';
      if (p === 'mag') return d.xr === 'glass';
      return false;
    },
  },
};

let loader;
export async function loadSkin(W, xr, cfg, onDone) {
  loader ??= new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  const gltf = await loader.loadAsync(cfg.f);
  const S = new THREE.Group(); S.rotation.y = cfg.ry; S.add(gltf.scene); S.updateMatrixWorld(true);

  // scale + place so the scanned slide lies exactly on the procedural slide
  const box = (f, root, space) => {
    const b = new THREE.Box3(), inv = space ? new THREE.Matrix4().copy(space.matrixWorld).invert() : null;
    root.traverse(o => { if (o.isMesh && f(o)) { const bb = new THREE.Box3().setFromObject(o, true); if (inv) bb.applyMatrix4(inv); b.union(bb); } });
    return b;
  };
  const sb = box(o => /^01_Slide/.test(o.name), S);
  W.root.updateMatrixWorld(true);
  const pb = box(o => o.userData.part === 'slide' && o.userData.xr === 'shell' && o.geometry.attributes.position.count > 500, W.root, W.root);
  const k = (pb.max.x - pb.min.x) / (sb.max.x - sb.min.x);
  S.scale.setScalar(k);
  S.position.set(pb.min.x - sb.min.x * k, pb.max.y - sb.max.y * k, 0);

  // pose the mechanism at rest, then re-parent each scanned mesh (keeping its world placement)
  const keepExplode = W.explode; W.explode = 0;
  W.setMagOut(0); W.pose(0, { mode: 'rest', locked: false, chambered: true, magIn: true, cocked: true });
  W.root.add(S); W.root.updateMatrixWorld(true);
  const N = { ...W.nodes, root: W.root };
  const meshes = []; S.traverse(o => { if (o.isMesh) meshes.push(o); });
  const real = { slide: [], frame: [] };
  for (const m of meshes) {
    const row = cfg.map.find(([re]) => re.test(m.name));
    if (!row) { m.removeFromParent(); continue; }      // internals: the procedural ones are animated
    const [, tgt, part, opt] = row;
    N[tgt].attach(m);
    m.castShadow = m.receiveShadow = true;
    m.userData.part = part;
    const mat = m.material = m.material.clone();
    if (mat.map) mat.map.anisotropy = 8;
    mat.userData.orig = { map: mat.map, color: mat.color.getHex(), metalness: mat.metalness, roughness: mat.roughness };
    if (part === 'slide') real.slide.push(mat);
    if (part === 'frame' && /^17_/.test(m.name)) real.frame.push(mat);
    xr.add(m, opt);
  }
  S.removeFromParent();
  W.root.traverse(o => { if (o.isMesh && !meshes.includes(o) && cfg.hide(o)) { o.visible = false; o.raycast = () => {}; } });
  W.explode = keepExplode;
  W.finishMats.real = real;
  onDone?.();
}
