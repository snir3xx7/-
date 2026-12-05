import * as THREE from '../vendor/three.module.min.js';
import { SYS } from './materials.js';

// Render modes:
//  normal  – PBR materials.
//  xray    – housings become a Fresnel "ghost" (edges glow, faces transparent),
//            moving parts are colour-coded by function, containers (barrel,
//            magazine) become tinted glass so the cartridge/bullet is visible.
//  cut     – housings and barrel are cut by a plane through the bore (z = 0).
//            The cut face is shaded with a section colour; internals stay whole,
//            like a museum cutaway.
const ghostVS = `
varying vec3 vN; varying vec3 vV;
#include <common>
#include <clipping_planes_pars_vertex>
void main(){
  vec4 mv = modelViewMatrix * vec4(position,1.0);
  vN = normalize(normalMatrix * normal); vV = normalize(-mv.xyz);
  gl_Position = projectionMatrix * mv;
  #include <clipping_planes_vertex>
}`;
const ghostFS = `
uniform vec3 uColor; uniform float uPower; uniform float uBase;
varying vec3 vN; varying vec3 vV;
#include <clipping_planes_pars_fragment>
void main(){
  #include <clipping_planes_fragment>
  float f = pow(1.0 - abs(dot(normalize(vN), normalize(vV))), uPower);
  gl_FragColor = vec4(uColor * (uBase + f * 1.6), uBase + f * 0.9);
}`;

export class XRay {
  constructor(renderer) {
    this.renderer = renderer;
    this.mode = 'normal';
    this.plane = new THREE.Plane(new THREE.Vector3(0, 0, -1), 0);
    this.meshes = [];
    this.ghost = new THREE.ShaderMaterial({
      uniforms: { uColor: { value: new THREE.Color(SYS.body.color) }, uPower: { value: 2.2 }, uBase: { value: 0.06 } },
      vertexShader: ghostVS, fragmentShader: ghostFS, transparent: true, depthWrite: false,
      blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
    });
    this.sysMat = {};
    for (const [k, v] of Object.entries(SYS)) {
      this.sysMat[k] = new THREE.MeshStandardMaterial({ color: v.color, emissive: v.color, emissiveIntensity: 0.28, metalness: 0.3, roughness: 0.45 });
      this.sysMat[k + ':glass'] = new THREE.MeshStandardMaterial({ color: v.color, emissive: v.color, emissiveIntensity: 0.15, transparent: true, opacity: 0.22, depthWrite: false, metalness: 0.2, roughness: 0.2, side: THREE.DoubleSide });
    }
    this.edgeMat = new THREE.LineBasicMaterial({ color: SYS.body.color, transparent: true, opacity: 0.55, blending: THREE.AdditiveBlending, depthWrite: false });
    this.capMat = new THREE.MeshBasicMaterial({ color: 0xa63a14, side: THREE.BackSide, clippingPlanes: [this.plane] });
    this.highlight = null;
  }

  // Register a mesh. opts.xr: 'shell' | 'glass' | 'solid'; opts.sys: key of SYS; opts.cut: clip in cutaway.
  add(mesh, { xr = 'solid', sys = 'body', cut = false } = {}) {
    const base = mesh.material;
    const d = mesh.userData;
    d.xr = xr; d.sys = sys; d.cut = cut; d.base = base;
    d.mats = {
      normal: base,
      xray: xr === 'shell' ? this.ghost : xr === 'glass' ? this.sysMat[sys + ':glass'] : this.sysMat[sys],
    };
    if (xr === 'shell' || xr === 'glass') {
      const e = new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry, 28), xr === 'shell' ? this.edgeMat : new THREE.LineBasicMaterial({ color: SYS[sys].color, transparent: true, opacity: 0.45, depthWrite: false }));
      e.visible = false; e.raycast = () => {}; e.renderOrder = 11; mesh.add(e); d.edges = e;
    }
    if (cut) {
      const c = base.clone(); c.clippingPlanes = [this.plane]; c.side = THREE.FrontSide;
      d.mats.cut = c;
      const cap = new THREE.Mesh(mesh.geometry, this.capMat);
      cap.visible = false; cap.raycast = () => {}; cap.renderOrder = -1;
      mesh.add(cap); d.cap = cap;
    } else d.mats.cut = base;
    this.meshes.push(mesh);
    return mesh;
  }

  setMode(mode) {
    this.mode = mode;
    this.renderer.localClippingEnabled = mode === 'cut';
    for (const m of this.meshes) {
      const d = m.userData;
      m.material = d.mats[mode] || d.base;
      if (d.cap) d.cap.visible = mode === 'cut';
      if (d.edges) d.edges.visible = mode === 'xray';
      m.renderOrder = mode === 'xray' && d.xr === 'shell' ? 10 : mode === 'xray' && d.xr === 'glass' ? 5 : 0;
    }
    this.applyHighlight();
  }

  // Highlight a set of meshes (by part key); everything else is dimmed.
  setHighlight(key) { this.highlight = key; this.applyHighlight(); }
  applyHighlight() {
    for (const m of this.meshes) {
      const d = m.userData;
      const on = !this.highlight || d.part === this.highlight;
      if (!d._hl) d._hl = {};
      let mat = m.material;
      if (this.highlight) {
        const k = this.mode + ':' + (on ? 'on' : 'off');
        if (!d._hl[k]) {
          const c = (d.mats[this.mode] || d.base).clone();
          if (!on) { c.transparent = true; c.opacity = (c.opacity ?? 1) * 0.12; c.depthWrite = false; if (c.uniforms) c.uniforms = THREE.UniformsUtils.clone(c.uniforms), c.uniforms.uBase.value = 0.0, c.uniforms.uColor.value.multiplyScalar(0.25); }
          else if (c.emissive) { c.emissive = new THREE.Color(0xffa040); c.emissiveIntensity = 0.55; }
          d._hl[k] = c;
        }
        mat = d._hl[k];
      } else mat = d.mats[this.mode] || d.base;
      m.material = mat;
    }
  }
}
