import * as THREE from 'three';

// Physically based surfaces. Values chosen like a look-dev artist would:
// nitrided steel is dark and fairly glossy, polymer is rough and non-metallic,
// brass/copper are fully metallic with low roughness.
export function createMaterials() {
  const std = (o) => new THREE.MeshStandardMaterial(o);
  return {
    slide:   std({ color: 0x23252a, metalness: 0.75, roughness: 0.38 }),
    polymer: std({ color: 0x1c1d1f, metalness: 0.0,  roughness: 0.78 }),
    polymer2: std({ color: 0x18191b, metalness: 0.0, roughness: 0.95 }),
    alum:    std({ color: 0x2b2c2e, metalness: 0.55, roughness: 0.55 }),  // anodised receiver
    barrel:  std({ color: 0x4a4b4f, metalness: 0.85, roughness: 0.32 }),
    steel:   std({ color: 0x8a8d93, metalness: 0.9,  roughness: 0.3 }),
    dark:    std({ color: 0x121314, metalness: 0.6,  roughness: 0.5 }),
    spring:  std({ color: 0xb9bcc2, metalness: 0.95, roughness: 0.25 }),
    brass:   std({ color: 0xd7a443, metalness: 1.0,  roughness: 0.28 }),
    copper:  std({ color: 0xc0703f, metalness: 1.0,  roughness: 0.3 }),
    primer:  std({ color: 0xb7b0a0, metalness: 1.0,  roughness: 0.35 }),
    orange:  std({ color: 0xe0661c, metalness: 0.0,  roughness: 0.6 }),
    white:   std({ color: 0xf2efe6, metalness: 0.0,  roughness: 0.5 }),
    coyote:  std({ color: 0x7a6447, metalness: 0.0,  roughness: 0.85 }),
    green:   std({ color: 0x48642a, metalness: 0.0,  roughness: 0.6 }),
  };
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
