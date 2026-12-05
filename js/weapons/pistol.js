import * as THREE from 'three';
import { profile, rod, lathe, springGeom, setLen, cartridge, CART, ease, seg, clamp, lerp, csg, box, cyl, shape, prismX } from '../geom.js';
import { solveBallistics } from '../ballistics.js';

// ─────────────────────────────────────────────────────────────────────────────
// Striker-fired 9×19 pistol, Glock-17 Gen5 class dimensions (mm).
// Operating system: short recoil, Browning-type tilting barrel.
// Axes: +X toward the muzzle, +Y up, +Z = the pistol's right side (ejection side).
// Bore axis y = 0, breech face in battery x = −26.
//
// Modelling: each housing starts as a side silhouette (extruded) intersected with
// its cross-section (prism), then machined with boolean cuts: ejection port,
// hollow slide, striker channel, serrations, rail grooves, hollow grip/magwell.
// ─────────────────────────────────────────────────────────────────────────────

const BF = -26, MUZ = 88.6;
const TRAVEL = 38, STOP = 36.5, EJECT_S = 26, STRIP_S = 34, COCK_S = 6;
const UNLOCK_A = 3, UNLOCK_B = 5.5, TILT = 0.028, PIVOT = 85;
const GRIP = 22 * Math.PI / 180, TG = Math.tan(GRIP);
const DY = 5.3, TOP_REAR_X = -60, TOP_Y = -12.5, CAP = 17;
const SLIDE_HALF = 12.75;

export function createPistol(M, xr) {
  const ball = solveBallistics({ mass: 0.008, bore: 9.01, travel: 98, vMuzzle: 375, tp: 0.00011, a: 1.6 });
  const tE = ball.tExit;

  const root = new THREE.Group(); root.name = 'pistol';
  const R = (geo, mat, part, opt = {}) => { const m = new THREE.Mesh(geo, mat); m.castShadow = m.receiveShadow = true; m.userData.part = part; xr.add(m, opt); return m; };

  // ═══ Slide ═══════════════════════════════════════════════════════════════
  const slide = new THREE.Group(); root.add(slide);
  {
    const side = shape([['m', -97.5, -12], ['l', 44, -12], ['l', 44.5, -21.5], ['l', 82.5, -21.5], ['q', 88.5, -21.5, 88.5, -15],
      ['l', 88.5, 10.5], ['q', 88.5, 13.5, 85.5, 15.2], ['l', -95.5, 15.2], ['q', -97.5, 15.2, -97.5, 13]]);
    const slab = profile(side, 2 * SLIDE_HALF, { bevel: 0.7, curveSegs: 2, curveSegments: 10 });
    // cross-section: flat sides, 45° top chamfers
    const xs = prismX([[-SLIDE_HALF - 1, -30], [SLIDE_HALF + 1, -30], [SLIDE_HALF + 1, 10.4], [9.2, 15.4], [-9.2, 15.4], [-SLIDE_HALF - 1, 10.4]], -100, 92);
    const ops = [
      ['&', xs],
      ['-', box(-97, 44, -13, -10.4, -10.2, 10.2)],                 // underside channel between the rails
      ['-', box(BF, 12, -32, 14.7, -7.7, 7.7)],                      // barrel-hood pocket
      ['-', box(12, 84, -32, 7.6, -7.2, 7.2)],                       // barrel tunnel + recoil-spring tunnel
      ['-', cyl('x', 80, 95, 6.95, 0, 0, 40)],                       // muzzle opening
      ['-', cyl('x', 80, 95, 2.4, -16.5, 0, 20)],                    // guide-rod tip hole
      ['-', box(-27, 12, 1.2, 22, -4.2, 22)],                        // ejection port (top + right wall)
      ['-', cyl('x', -95.5, -29, 3.4, 0, 0, 24)],                    // striker channel
      ['-', cyl('x', -30, BF + 0.2, 1.3, 0, 0, 16)],                 // firing-pin hole in the breech face
      ['-', box(-84, -27, -14, -1, -1.7, 1.7)],                      // striker-lug slot
      ['-', box(-46.5, -24, -0.4, 3.9, 11.6, 14)],                   // extractor slot (right)
    ];
    for (let i = 0; i < 9; i++) for (const z of [1, -1])                // rear cocking serrations
      ops.push(['-', box(-93.2 + i * 2.55, -92.0 + i * 2.55, -9, 11.2, z * 12.25 - 2, z * 12.25 + 2)]);
    for (let i = 0; i < 6; i++) for (const z of [1, -1])                // front serrations
      ops.push(['-', box(50 + i * 2.55, 51.2 + i * 2.55, -9, 11.2, z * 12.25 - 2, z * 12.25 + 2)]);
    slide.add(R(csg(slab, ops), M.slide, 'slide', { xr: 'shell', sys: 'lock', cut: true }));
    // rear cover plate
    const plate = R(profile([[-0.5, -8.5], [0.5, -8.5], [0.5, 10], [-0.5, 10]], 15, { bevel: 0.4 }), M.polymer2, 'slide', { xr: 'shell', sys: 'lock' });
    plate.position.set(-97.6, 0, 0); slide.add(plate);
    // front sight: post + white dot
    slide.add(R(profile([[76.5, 14.6], [83.5, 14.6], [82.6, 20.6], [77.6, 20.6]], 3.4, { bevel: 0.3 }), M.dark, 'sights', { sys: 'body' }));
    const dot = R(new THREE.CylinderGeometry(0.85, 0.85, 0.4, 16), M.white, 'sights', { sys: 'body' }); dot.rotation.z = Math.PI / 2; dot.position.set(77.35, 18.9, 0); slide.add(dot);
    // rear sight: base + U notch with a white outline
    const rsShape = shape([['m', -8, 0], ['l', 8, 0], ['l', 7.2, 6.2], ['l', 2.2, 6.2], ['l', 2.2, 3.6], ['q', 2.2, 1.4, 0, 1.4], ['q', -2.2, 1.4, -2.2, 3.6], ['l', -2.2, 6.2], ['l', -7.2, 6.2]]);
    const rsG = profile(rsShape, 6, { bevel: 0.35, curveSegments: 10 }); rsG.rotateY(Math.PI / 2);
    const rs = R(rsG, M.dark, 'sights', { sys: 'body' }); rs.position.set(-89.5, 15.1, 0); slide.add(rs);
    const uG = new THREE.TorusGeometry(2.2, 0.32, 8, 20, Math.PI); uG.rotateZ(Math.PI); uG.rotateY(Math.PI / 2);
    const u = R(uG, M.white, 'sights', { sys: 'body' }); u.position.set(-92.6, 15.1 + 3.6, 0); slide.add(u);
  }

  // striker assembly (inside the slide)
  const striker = new THREE.Group(); slide.add(striker);
  striker.add(R(lathe([[-55, 0], [-55, 2.2], [-22, 2.2], [-21, 3.3], [-18, 3.3], [-17, 2.6], [-4, 2.6], [-3, 1.2], [0, 1.0], [0, 0]]), M.steel, 'striker', { sys: 'fire' }));
  const sLug = R(new THREE.BoxGeometry(3.4, 11, 2.6), M.steel, 'striker', { sys: 'fire' }); sLug.position.set(-30, -7.5, 0); striker.add(sLug);
  const sSpring = R(springGeom(16, 2.2, 0.35), M.spring, 'striker', { sys: 'spring' }); slide.add(sSpring);
  const plunger = R(rod(6, 1.5, 12), M.steel, 'fpsafety', { sys: 'fire' }); plunger.rotation.z = Math.PI / 2; plunger.position.set(-40, -9.5, 0); slide.add(plunger);
  const exA = R(profile(shape([['m', -46, -0.2], ['l', -26.2, -0.2], ['l', -24.6, 1.6], ['l', -26.2, 3.7], ['l', -46, 3.7]]), 1.6, { bevel: 0.25 }), M.steel, 'extractor', { sys: 'feed' });
  exA.position.z = 12.55; slide.add(exA);
  slide.add(R(box(-26.4, -24.8, 0, 3.4, 5.6, 12), M.steel, 'extractor', { sys: 'feed' }));

  // ═══ Barrel ══════════════════════════════════════════════════════════════
  const barrelPivot = new THREE.Group(); root.add(barrelPivot);
  const barrel = new THREE.Group(); barrel.position.x = -PIVOT; barrelPivot.add(barrel);
  {
    const hood = csg(profile([[BF, -7], [12, -7], [12, 7], [6, 14.25], [BF, 14.25]], 14.6, { bevel: 0.7 }), [
      ['+', profile([[-21, -13.5], [-5, -13.5], [-2.5, -7], [-23, -7]], 8, { bevel: 0.5 })],   // locking lug
      ['-', cyl('x', BF - 1, BF + 19.3, 5.0, 0, 0, 40)],                                           // chamber
      ['-', cyl('x', BF + 19, 13, 4.5, 0, 0, 32)],                                                 // bore
      ['-', box(-3, 3, -3, 3, -4, 4), [BF, -5.6, 0], [0, 0, Math.PI / 4]],                          // feed ramp
    ]);
    barrel.add(R(hood, M.barrel, 'barrel', { xr: 'glass', sys: 'lock', cut: true }));
    barrel.add(R(lathe([[12, 4.5], [12, 6.7], [87.6, 6.7], [88.6, 5.9], [88.6, 5.1], [88.0, 4.5], [12, 4.5]], 40), M.barrel, 'barrel', { xr: 'glass', sys: 'lock', cut: true }));
  }

  // ═══ Recoil spring assembly ═══════════════════════════════════════════════
  const rsa = new THREE.Group(); root.add(rsa);
  const rodM = R(rod(87, 1.9, 16), M.steel, 'spring', { sys: 'spring' }); rodM.position.set(-3, -16.5, 0); rsa.add(rodM);
  const rBase = R(lathe([[-8, 0], [-8, 4.2], [-3, 4.2], [-3, 2.5], [0, 2.5], [0, 0]], 24), M.polymer2, 'spring', { sys: 'spring' }); rBase.position.set(0, -16.5, 0); rsa.add(rBase);
  const rSpring = R(springGeom(14, 4.6, 0.55), M.spring, 'spring', { sys: 'spring' }); rSpring.position.set(0, -16.5, 0); root.add(rSpring);

  // ═══ Frame (polymer) ═════════════════════════════════════════════════════
  {
    const frameShape = shape([
      ['m', 74, -21.8], ['l', 74, -27.2], ['q', 74, -30, 71, -30], ['l', 16, -30],
      ['q', 14, -30, 13.6, -32.5], ['l', 12.3, -48.5], ['q', 11.6, -55.5, 4, -55.5], ['l', -30, -55.5],
      ['q', -37, -55.5, -39, -60], ['l', -62.2, -117.5], ['q', -63.5, -121, -66.5, -123.3], ['q', -69, -126, -73, -126],
      ['l', -121.5, -126], ['q', -126.8, -126, -126, -121], ['q', -115, -86, -97, -48], ['q', -90.5, -34, -92.5, -27.5],
      ['q', -95, -20.5, -102.5, -16.6], ['q', -106.5, -14, -103, -12], ['l', 40, -12], ['l', 43, -21.8],
    ], [[['m', 7, -32.5], ['l', 6.3, -45.5], ['q', 6, -49.5, 2, -49.5], ['l', -26, -49.5], ['q', -31.5, -49.5, -32, -44], ['l', -32, -34.5], ['q', -32, -31, -28.5, -31], ['l', 4.5, -31], ['q', 7, -31, 7, -32.5]]]);
    const frameSlab = profile(frameShape, 26.4, { bevel: 2.4, curveSegs: 4, curveSegments: 12 });
    const gripShape = shape([['m', -36, -52], ['l', -61, -116], ['q', -63, -121, -67, -122.5], ['l', -121, -122.5], ['q', -124, -122, -123.5, -118], ['q', -112, -84, -96, -50], ['q', -92, -40, -91, -38], ['l', -50, -38]]);
    const gripSlab = profile(gripShape, 30.5, { bevel: 3.4, curveSegs: 5, curveSegments: 12 });
    const frameGeo = csg(frameSlab, [
      ['+', gripSlab],
      ['-', profile([[-26.8, -8], [-64.6, -8], [-117.9, -140], [-80.1, -140]], 23.6, { bevel: 0 })],   // magazine well
      ['-', box(-72, 32, -25.5, -10, -9.6, 9.6)],                                                        // trigger-mechanism cavity
      ['-', box(-19, -5, -33, -20, -3.4, 3.4)],                                                          // trigger slot
      ['-', box(46, 76, -27.6, -25.3, 11.4, 22)], ['-', box(46, 76, -27.6, -25.3, -22, -11.4)],          // accessory rail grooves
      ['-', box(57.5, 62.5, -32, -26.3, -22, 22)],                                                       // rail cross-slot
      ['-', box(43, 76, -23, -21, -10.5, 10.5)],                                                         // slide-rail channel under the nose
    ]);
    root.add(R(frameGeo, M.polymer, 'frame', { xr: 'shell', sys: 'body', cut: true }));
    for (const [x, y] of [[-12, -23], [2, -19], [-60, -19]]) root.add(R(cyl('z', -13.45, 13.45, 1.55, x, y, 20), M.steel, 'frame', { sys: 'body' }));
  }
  // takedown lever (tabs on both sides)
  const tdl = new THREE.Group(); tdl.position.set(-8, -14.8, 0); root.add(tdl);
  for (const z of [-1, 1]) { const t = R(profile(shape([['m', -3.2, -2], ['l', 3.2, -2], ['l', 2.6, 2.2], ['l', -2.6, 2.2]]), 1.5, { bevel: 0.3 }), M.steel, 'frame', { sys: 'lock' }); t.position.z = z * 13.7; tdl.add(t); }
  // locking block, trigger housing, ejector, connector
  const lockBlock = R(box(-14, -2, -21.5, -13.6, -6, 6), M.steel, 'lockblock', { sys: 'lock' }); root.add(lockBlock);
  // trigger housing (with ejector + connector) comes out of the frame as one unit
  const housing = new THREE.Group(); root.add(housing);
  housing.add(R(box(-74, -50, -26, -13, -7, 7), M.steel, 'housing', { sys: 'fire' }));
  housing.add(R(box(-52.5, -49.5, -13, -4, -4.3, -2.1), M.steel, 'ejector', { sys: 'feed' }));
  housing.add(R(box(-61.5, -54.5, -19, -13, -5.4, -4.4), M.steel, 'tbar', { sys: 'fire' }));
  // slide stop (ambidextrous) — lever on both sides
  const slideStop = new THREE.Group(); root.add(slideStop);
  for (const z of [-1, 1]) {
    const l = R(profile(shape([['m', -27, -15.2], ['l', -10, -15.2], ['q', -8, -15.2, -8, -13.2], ['l', -8, -12.4], ['l', -21, -12.4], ['q', -24, -11.6, -27, -12.8]]), 1.6, { bevel: 0.35 }), M.steel, 'slidestop', { sys: 'lock' });
    l.position.z = z * 13.85; slideStop.add(l);
  }
  // magazine catch (left side, behind the trigger guard)
  const magCatch = R(profile(shape([['m', -38.5, -44.5], ['l', -32.5, -44.5], ['q', -31.3, -44.5, -31.3, -43], ['l', -31.3, -36.5], ['q', -31.3, -35, -32.5, -35], ['l', -38.5, -35], ['q', -39.7, -35, -39.7, -36.5], ['l', -39.7, -43], ['q', -39.7, -44.5, -38.5, -44.5]]), 1.6, { bevel: 0.4 }), M.polymer2, 'magcatch', { sys: 'feed' });
  magCatch.position.z = -13.9; root.add(magCatch);

  // ═══ Trigger + trigger bar ═══════════════════════════════════════════════
  const trigger = new THREE.Group(); trigger.position.set(-12, -23, 0); root.add(trigger);
  trigger.add(R(profile(shape([['m', -2.6, 2.6], ['l', 2.4, 2.6], ['q', 3.6, -6, 3.2, -11], ['q', 2.6, -18, -1.2, -21.6], ['q', -3.2, -22.6, -4, -20.8], ['q', -1.6, -17, -2.2, -11], ['q', -2.6, -6, -2.6, 2.6]]), 6.6, { bevel: 0.9, curveSegments: 10 }), M.polymer2, 'trigger', { sys: 'fire' }));
  const tsafety = R(profile(shape([['m', -0.6, -6], ['l', 1.6, -6], ['q', 2.6, -12, 0.6, -17.4], ['l', -0.9, -16], ['q', 0.4, -11, -0.6, -6]]), 2, { bevel: 0.25 }), M.dark, 'trigger', { sys: 'fire' });
  tsafety.position.x = 0.9; trigger.add(tsafety);
  const tSpring = R(springGeom(8, 1.2, 0.25, 10), M.spring, 'trigger', { sys: 'spring' }); tSpring.position.set(-48, -14.5, 3); root.add(tSpring);
  const tbar = new THREE.Group(); root.add(tbar);
  tbar.add(R(box(-59, -11, -16, -14, -4, -2.8), M.steel, 'tbar', { sys: 'fire' }));
  tbar.add(R(box(-59.5, -55.5, -15.2, -12.5, -3.4, 3.4), M.steel, 'tbar', { sys: 'fire' }));

  // ═══ Magazine ════════════════════════════════════════════════════════════
  const mag = new THREE.Group(); root.add(mag);
  {
    const outer = profile([[-27.5, -8], [-64, -8], [-109.2, -121], [-72.7, -121]], 22, { bevel: 1.2, curveSegs: 2 });
    const body = csg(outer, [
      ['-', profile([[-29.6, -6], [-61.9, -6], [-106.6, -119.4], [-74.3, -119.4]], 19.2, { bevel: 0 })],
      ['-', box(-56, -36, -10, -5, -8, 8)],
    ]);
    mag.add(R(body, M.magPoly, 'mag', { xr: 'glass', sys: 'feed', cut: true }));
    const fp = shape([['m', -70.5, -120.5], ['l', -111, -120.5], ['q', -113.5, -121, -113.4, -123.5], ['l', -113, -126], ['l', -71, -126], ['q', -67.5, -126, -67.6, -123.6], ['q', -67.8, -120.5, -70.5, -120.5]]);
    mag.add(R(profile(fp, 25, { bevel: 1, curveSegments: 8 }), M.magPoly, 'mag', { xr: 'glass', sys: 'feed', cut: true }));
  }
  const follower = R(profile([[0, 0], [-31, 0], [-32, -4], [-1, -4]], 18.6, { bevel: 0.6 }), M.orange, 'mag', { sys: 'feed' }); mag.add(follower);
  const mSpring = R(springGeom(9, 7.5, 0.5), M.spring, 'mag', { sys: 'spring' });
  mSpring.rotation.z = Math.PI / 2 - GRIP; mSpring.scale.set(1, 1.7, 1.15); mag.add(mSpring);

  // ═══ Ammunition ══════════════════════════════════════════════════════════
  const mkRound = () => {
    const c = cartridge(CART.p9, M);
    c.traverse(o => { if (o.isMesh) { o.castShadow = true; o.userData.part = 'ammo'; xr.add(o, { sys: 'ammo' }); } });
    return c;
  };
  const magRounds = []; for (let i = 0; i < CAP; i++) { const r = mkRound(); mag.add(r); magRounds.push(r); }
  const chamberRound = mkRound(); root.add(chamberRound);
  const flyBullet = R(lathe(CART.p9.bulletPts), M.copper, 'ammo', { sys: 'ammo' }); root.add(flyBullet); flyBullet.visible = false;
  const rowPos = (L, out) => { out.x = TOP_REAR_X - L * DY * TG; out.y = TOP_Y - L * DY; return out; };

  // ═══ Kinematics ═══════════════════════════════════════════════════════════
  const tC0 = tE + 1.0, tCd = 7.6, tD0 = tC0 + tCd, tR0 = tD0 + 0.8, tRd = 10;
  const tBattery = tR0 + tRd;
  const sFire = (t, lockBack) => {
    if (t <= 0) return 0;
    if (t <= tE) return 1.6 * ball.bullet(t).x / ball.travel;
    if (t <= tC0) return 1.6 + 5.9 * (t - tE);
    if (t <= tD0) { const u = t - tC0; return 7.5 + 6.5 * u - 0.329 * u * u; }
    if (t <= tR0) return TRAVEL - 0.4 * Math.sin(Math.PI * (t - tD0) / 0.8);
    const u = clamp((t - tR0) / tRd), s = TRAVEL * (1 - Math.pow(u, 1.5));
    return lockBack ? Math.max(STOP, s) : s;
  };
  const RELEASE_D = 9;
  const findT = (f, target, a, b, rising) => { for (let t = a; t <= b; t += 0.005) if (rising ? f(t) >= target : f(t) <= target) return t; return b; };
  const tEject = findT(t => sFire(t, false), EJECT_S, 0, tD0, true);
  const tStop = findT(t => sFire(t, true), STOP + 0.01, tR0, tBattery, false);

  const trigPull = (t, c) => {
    if (c.mode !== 'fire' && c.mode !== 'dry') return 0;
    if (t < -40) return 0;
    if (t < -2.5) return ease.inOut(seg(t, -40, -2.5));
    if (t < 30) return 1;
    return 1 - ease.out(seg(t, 30, 42));
  };

  // Manual handling (finger on the slide). main.js feeds the slide travel s.
  const manual = {
    m: null,
    begin(st) {
      const s0 = st.locked ? STOP : 0;
      this.m = { s: s0, sMax: s0, item: st.chambered && !st.locked ? 'live' : null, ejected: false,
        armed: st.locked && st.magIn && st.mag > 0, magIn: st.magIn, mag: st.mag, cockedStart: st.cocked || st.locked };
      return s0;
    },
    set(s) {
      const m = this.m, ev = [];
      s = clamp(s, 0, TRAVEL);
      if (s > m.s) {
        if (m.item && !m.ejected && s >= EJECT_S) { m.ejected = true; ev.push({ type: 'ejectLive' }); }
        if (!m.armed && m.magIn && m.mag > 0 && s >= STRIP_S) m.armed = true;
      }
      if (m.s > 0.6 && s <= 0.6) ev.push({ type: 'battery' });
      m.s = s; m.sMax = Math.max(m.sMax, s);
      return ev;
    },
    // where the slide goes when the finger lets go: forward, or onto the slide stop (empty magazine)
    restTarget() { const m = this.m; return (m.magIn && m.mag === 0 && m.sMax >= STOP - 0.5) ? STOP : 0; },
    commit(st) {
      const m = this.m; if (!m) return;
      if (m.s <= 0.01) {
        if (m.armed) { st.chambered = true; st.mag = m.mag - 1; }
        else st.chambered = !!(m.item && !m.ejected);
        st.locked = false;
        st.cocked = m.cockedStart || m.sMax >= COCK_S;
      } else { st.locked = true; st.chambered = false; st.cocked = false; }
      this.m = null;
    },
  };

  const tmp = { x: 0, y: 0 };
  function pose(t, c) {
    undoExplode();
    let s, pull = 0, rel, disc = false, showLock = false;
    let n0 = c.mag, feeding = false, item = null, fired = false, magIn = c.magIn !== false;
    if (c.mode === 'manual' && manual.m) {
      const m = manual.m; s = m.s; n0 = m.mag; magIn = m.magIn;
      feeding = m.armed; item = m.item && !m.ejected ? 'live' : null;
      rel = (m.cockedStart || m.sMax >= COCK_S) ? Math.min(0, -4.5 + s) : 0;
      showLock = m.magIn && m.mag === 0 && s >= STOP - 0.6;
    } else {
      if (c.mode === 'fire') s = sFire(t, c.lockBack);
      else if (c.mode === 'release') s = t <= 0 ? STOP : STOP * (1 - Math.pow(clamp(t / RELEASE_D), 1.5));
      else s = c.locked ? STOP : 0;
      fired = c.mode === 'fire';
      pull = trigPull(t, c);
      if (fired) {
        if (t < -2.5) rel = -4.5 - 2 * pull;
        else if (t < 0) rel = -6.5 + 6.5 * ease.in(seg(t, -2.5, 0));
        else if (t < tR0) rel = 0;
        else rel = c.lockBack ? 0 : Math.min(0, -4.5 + s);
        disc = t > -2.5 && t < 40;
        feeding = c.feeds && t > tR0;
        item = t < tEject ? 'case' : null;
        showLock = c.lockBack && t >= tStop - 4;
      } else if (c.mode === 'release') {
        rel = Math.min(0, -4.5 + s); feeding = magIn && c.mag > 0;
      } else if (c.mode === 'dry') {
        rel = c.strikerFall ? (t < -2.5 ? -4.5 - 2 * pull : 0) : 0; disc = true;
        item = c.chambered && !c.locked ? 'live' : null; showLock = c.locked;
      } else {
        rel = c.locked || c.cocked === false ? 0 : -4.5; item = c.chambered && !c.locked ? 'live' : null; showLock = c.locked;
      }
    }
    // barrel: locked to the slide for 3 mm, then cams down on the locking block and stops
    const k = ease.inOut(seg(s, UNLOCK_A, UNLOCK_B));
    const bOff = -(Math.min(s, UNLOCK_A) + 1.5 * k), tilt = TILT * k;
    slide.position.x = -s;
    barrelPivot.position.set(PIVOT + bOff, 0, 0); barrelPivot.rotation.z = tilt;
    rsa.position.x = bOff;
    const sprRear = bOff + 0.2, sprFront = 84 - s;
    rSpring.position.x = sprRear; setLen(rSpring, sprFront - sprRear);
    trigger.rotation.z = -0.3 * pull;
    striker.position.x = BF + 1 + rel;
    sSpring.position.x = -95.5; setLen(sSpring, (BF + 1 + rel - 20) - (-95.5));
    tbar.position.set(-6 * pull, disc ? -1.6 : 0, 0);
    plunger.position.y = -9.5 + (s < 0.5 ? 1.4 * pull : 0);
    slideStop.position.y = showLock ? 2.4 : 0;

    // magazine stack
    mag.visible = magIn || (c.magOut || 0) > 0;
    const bf = BF - s;
    const strip = feeding && n0 > 0 ? seg(bf, -61, BF) : 0;
    const rise = strip > 0 ? ease.out(seg(strip, 0.05, 0.4)) : 0;
    for (let i = 0; i < CAP; i++) {
      const r = magRounds[i];
      if (i >= n0) { r.visible = false; continue; }
      r.visible = true;
      const col = (n0 - 1 - i) % 2 ? 2.6 : -2.6;
      if (i === 0 && strip > 0) {
        const rearX = Math.max(TOP_REAR_X, bf);
        const ry = lerp(TOP_Y, 0, ease.inOut(seg(strip, 0.45, 0.97)));
        const ny = lerp(TOP_Y, 0, ease.inOut(seg(strip, 0.05, 0.62)));
        r.position.set(rearX, ry, lerp(col, 0, seg(strip, 0, 0.5))); r.rotation.z = Math.atan2(ny - ry, CART.p9.len);
        continue;
      }
      rowPos(strip > 0 ? i - rise : i, tmp); r.position.set(tmp.x, tmp.y, col); r.rotation.z = 0;
    }
    rowPos(strip > 0 ? n0 - rise : n0, tmp);
    follower.position.set(tmp.x + 30, tmp.y + 0.3, 0);
    const fy = tmp.y - 3, fx = tmp.x + 14, by = -119, bx = fx - (fy - by) * TG;
    mSpring.position.set(bx, by, 0); setLen(mSpring, (fy - by) / Math.cos(GRIP));

    // chamber: live round or fired case, riding the extractor once the slide moves
    chamberRound.visible = !!item;
    if (item) {
      const caseOut = seg(s, UNLOCK_B, 12), drop = (BF - PIVOT) * Math.sin(tilt);
      chamberRound.position.set(BF - s, drop * (1 - caseOut), 0);
      chamberRound.rotation.z = tilt * (1 - caseOut);
      chamberRound.userData.parts.bullet.visible = item === 'live' && !(fired && t >= 0);
    }
    flyBullet.visible = fired && t >= 0 && t < tE;
    if (flyBullet.visible) flyBullet.position.set(BF + CART.p9.seat + ball.bullet(t).x + bOff, 0, 0);
    mag.position.set(-magAxis.x * magOutU * 150, -magAxis.y * magOutU * 150, 0);
    applyExplode(ease.inOut(clamp(api.explode)));
    return { s, bOff, tilt, pull, rel, strip };
  }

  const magAxis = new THREE.Vector2(Math.sin(GRIP), Math.cos(GRIP));
  let magOutU = 0;
  const setMagOut = (u) => { magOutU = u; };

  // ═══ Exploded view (field strip, then the internals pulled sideways) ═══
  const EXP = [
    [slide, [0, 72, 0]], [barrelPivot, [10, 40, 0]], [rsa, [0, 22, 0]], [rSpring, [0, 22, 0]],
    [striker, [-70, 0, 0]], [sSpring, [-70, 0, 0]], [plunger, [0, 14, 0]],
    [trigger, [0, -10, 46]], [tbar, [0, -10, 46]], [tSpring, [0, 0, 46]], [housing, [-10, 0, 46]], [lockBlock, [0, 0, -40]],
    [slideStop, [0, 0, 0]], [magCatch, [0, 0, -22]], [tdl, [0, 0, 0]], [chamberRound, [0, 40, 0]],
  ];
  // ambidextrous parts: both levers spread sideways from the centre
  const lat = [...slideStop.children.map(c => [c, 22]), ...tdl.children.map(c => [c, 18])].map(([c, d]) => [c, c.position.z, d]);
  let lastU = 0;
  function undoExplode() {    // remove last frame's offsets (pose only sets some coordinates absolutely)
    if (lastU <= 0) return;
    for (const [o, [x, y, z]] of EXP) { o.position.x -= x * lastU; o.position.y -= y * lastU; o.position.z -= z * lastU; }
    lastU = 0;
  }
  function applyExplode(u) {
    for (const [c, z0, d] of lat) c.position.z = z0 + Math.sign(z0) * d * u;
    mag.position.x -= magAxis.x * 70 * u; mag.position.y -= magAxis.y * 70 * u;
    if (u <= 0) return;
    for (const [o, [x, y, z]] of EXP) { o.position.x += x * u; o.position.y += y * u; o.position.z += z * u; }
    lastU = u;
  }
  // screen labels for the exploded view: [part key, object, local point]
  const labelAnchors = [
    ['slide', slide, [-40, 16, 0]], ['barrel', barrel, [60, 7, 0]], ['spring', rsa, [40, -12, 0]], ['striker', striker, [-50, 3, 0]],
    ['trigger', trigger, [0, -18, 4]], ['housing', housing, [-62, -26, 7]], ['lockblock', lockBlock, [-8, -21, -6]],
    ['mag', mag, [-90, -110, 12]], ['frame', root, [-100, -90, 15]], ['extractor', slide, [-36, 2, 14]], ['sights', slide, [80, 21, 0]],
  ];

  // ═══ World-space helpers ═══════════════════════════════════════════════
  const muzzleWorld = (v = new THREE.Vector3()) => { v.set(MUZ, 0, 0); barrel.localToWorld(v); return v; };
  const boreDir = (v = new THREE.Vector3()) => { v.set(1, 0, 0).transformDirection(barrel.matrixWorld); return v; };
  const slideAxis = () => {   // two world points along the slide, 10 mm apart (rearward), for the drag gesture
    const a = new THREE.Vector3(-40, 10, 0), b = new THREE.Vector3(-50, 10, 0);
    root.localToWorld(a); root.localToWorld(b); return [a, b];
  };

  const phases = [
    { t0: -40, t1: -2.5, title: 'לחיצה על ההדק', text: 'מוט ההדק נע לאחור ומשלים את דריכת הנוקר, שהייתה חלקית. בדרך הוא דוחף מעלה את בוכנת נצרת הנוקר וכך פותח לנוקר את הדרך. לשונית הביטחון במרכז ההדק כבר שוחררה.' },
    { t0: -2.5, t1: 0, title: 'שחרור הנוקר', text: 'המחבר מסיט את מוט ההדק מטה. הצלב משחרר את בליטת הנוקר, והקפיץ מאיץ את הנוקר קדימה. משך התנועה הזו, "זמן נעילה", הוא כ־2.5 מ״ש.' },
    { t0: 0, t1: tE, title: 'הצתה ותנועת הקליע', text: `קצה הנוקר מועך את הפיקה וזו מציתה את אבק השריפה. תוך כ־${(ball.tPeak * 1000).toFixed(0)} מיקרו־שניות הלחץ מגיע לשיא של כ־${ball.peak.toFixed(0)} MPa. התרמיל מתרחב ואוטם את בית הבליעה, והקליע מואץ לאורך החריקה.` },
    { t0: tE, t1: tE + 0.35, title: 'יציאה מהלוע ורתע נעול', text: `הקליע יוצא מהלוע ב־${ball.vMuzzle} מ׳/ש׳, עם אנרגיה של כ־${ball.energy.toFixed(0)} ג׳אול. עד עכשיו הקנה והמחלק נעו יחד, נעולים, כ־1.6 מ״מ בלבד. כך הבריח נשאר סגור עד שהלחץ יורד לרמה בטוחה.` },
    { t0: tE + 0.35, t1: tE + 0.75, title: 'פתיחת הנעילה', text: 'אחרי כ־3 מ״מ תנועה משותפת, זיז הקנה פוגש את גוש הנעילה. אחורי הקנה נוטה מטה כ־3 מ״מ, תא הבליעה יוצא מחלון הפליטה, והקנה נעצר. המחלק ממשיך לבדו.' },
    { t0: tE + 0.75, t1: tEject + 0.4, title: 'חילוץ ופליטה', text: 'החולץ אוחז בשפת התרמיל ומושך אותו לאחור. כשהתרמיל פוגע בפולט הקבוע שבצד שמאל, הוא מסתובב ונזרק ימינה, דרך חלון הפליטה.' },
    { t0: tEject + 0.4, t1: tR0, title: 'מקסימום רתע', text: 'הקפיץ המחזיר נדחס, המחלק מאבד מהירות ונעצר בסוף מהלכו, כ־38 מ״מ מאחור. מוט ההדק מנותק ולכן אי אפשר לירות שוב.' },
    { t0: tR0, t1: tBattery - 2, title: 'חזרה והזנה', text: 'הקפיץ דוחף את המחלק קדימה. פני הבריח פוגשים את שולי הכדור העליון במחסנית ודוחפים אותו קדימה. חוד הקליע עולה על כבש ההזנה לתוך בית הבליעה, והמחסנית מעלה את הכדור הבא.' },
    { t0: tBattery - 2, t1: tBattery + 0.5, title: 'נעילה ודריכה חלקית', text: 'במילימטרים האחרונים הקנה עולה וננעל בחלון הפליטה. הצלב של מוט ההדק תופס את בליטת הנוקר, כך שהנוקר נשאר דרוך חלקית (כ־60%). כל המחזור נמשך כ־20 מ״ש.' },
    { t0: tBattery + 0.5, t1: 55, title: 'איפוס ההדק', text: 'כשהיורה משחרר את ההדק, מוט ההדק חוזר קדימה ומעל המחבר. נשמע "קליק" ההתאפסות, והאקדח מוכן לירייה הבאה.' },
  ];

  const parts = [
    ['slide', 'מחלק', 'lock', 'החלק העליון שנע בכל ירייה. נושא את פני הבריח, הנוקר, החולץ והכוונות. גרור אותו לאחור כדי לדרוך את האקדח, או רק כמה מילימטרים כדי לבדוק את בית הבליעה.'],
    ['barrel', 'קנה', 'lock', '114 מ״מ עם חריקה פוליגונלית. בזמן הירייה הוא נעול במחלק, דרך ה"גג" שלו שנכנס לחלון הפליטה. אחרי 3 מ״מ של רתע הוא נוטה מטה ומשתחרר.'],
    ['lockblock', 'גוש נעילה', 'lock', 'שתל פלדה בגוף. זיז הקנה מחליק עליו והוא מטה את הקנה, וכך פותח את הנעילה.'],
    ['spring', 'קפיץ מחזיר ומוט מוליך', 'spring', 'אוגר את אנרגיית הרתע ומחזיר את המחלק קדימה. הוא גם קובע כמה חזק המחלק ננעל ובאיזו מהירות הוא חוזר.'],
    ['striker', 'נוקר וקפיץ נוקר', 'fire', 'במקום פטיש, נוקר ליניארי. במצב מנוחה הוא דרוך חלקית, ולחיצה על ההדק משלימה את הדריכה ומשחררת אותו.'],
    ['fpsafety', 'נצרת נוקר', 'fire', 'בוכנה שחוסמת את הנוקר. היא מתרוממת רק כשמוט ההדק נע לאחור, ולכן נפילה לא גורמת לירייה.'],
    ['trigger', 'הדק ולשונית ביטחון', 'fire', 'לחץ עליו כדי לירות. הלשונית שבמרכז ההדק חוסמת אותו מלזוז לאחור, אלא אם האצבע לוחצת עליה ישירות.'],
    ['tbar', 'מוט הדק, צלב ומחבר', 'fire', 'מוט ההדק מעביר את התנועה מההדק לצלב שאוחז בנוקר. המחבר מטה אותו מטה ברגע השבירה, ושוב בזמן הרתע, ובכך מונע ירי אוטומטי.'],
    ['housing', 'בית מנגנון ההדק', 'fire', 'שתל פלדה שמחזיק את המחבר ואת הפולט.'],
    ['extractor', 'חולץ', 'feed', 'טופר בצד ימין של פני הבריח. נתפס בחריץ התרמיל ומושך אותו מבית הבליעה.'],
    ['ejector', 'פולט', 'feed', 'בליטה קבועה. התרמיל הנמשך לאחור פוגע בה ומסתובב החוצה, ימינה.'],
    ['mag', 'מחסנית', 'feed', '17 כדורים בשתי שורות מדורגות. הקפיץ והמוליך הכתום דוחפים את הערימה כלפי מעלה, אל שפתי ההזנה.'],
    ['magcatch', 'תפס מחסנית', 'feed', 'לחץ עליו כדי לשחרר את המחסנית.'],
    ['slidestop', 'עצר מחלק', 'lock', 'כשהמחסנית מתרוקנת, המוליך מרים את העצר והמחלק נשאר פתוח. כשהמחלק פתוח, לחץ על העצר כדי לשחרר את המחלק ולהזין כדור.'],
    ['ammo', 'תחמושת 9×19', 'ammo', 'קליע של 8 גרם (124 גריין) בתרמיל באורך 19.15 מ״מ. הפיקה בבסיס מציתה את המטען.'],
    ['frame', 'גוף', 'body', 'גוף פולימר עם ידית אחיזה מחוספסת בזווית של 22°, שמורת הדק ומסילת אביזרים.'],
    ['sights', 'כוונות', 'body', 'להב קדמי עם נקודה וחריץ אחורי בצורת U. קו הכוונות כ־167 מ״מ.'],
  ].map(([key, name, sys, desc]) => ({ key, name, sys, desc }));

  const specs = [
    ['קליבר', '9×19 מ״מ'], ['מנגנון', 'רתע קצר, קנה נוטה'], ['קיבולת', '17+1'], ['אורך קנה', '114 מ״מ'],
    ['מהלך מחלק', `${TRAVEL} מ״מ`], ['מהירות לוע', `${ball.vMuzzle} מ׳/ש׳`], ['לחץ שיא (מודל)', `${ball.peak.toFixed(0)} MPa`],
    ['זמן בקנה', `${(ball.tExit * 1000).toFixed(0)} µs`], ['זמן מחזור', `≈${tBattery.toFixed(0)} מ״ש`], ['אנרגיית לוע', `${ball.energy.toFixed(0)} J`],
  ];

  const events = (c) => {
    if (c.mode === 'fire') {
      const ev = [{ t: -2.5, type: 'sear' }, { t: 0, type: 'shot' }, { t: tE, type: 'muzzle' }, { t: tEject, type: 'eject' }, { t: 42, type: 'reset' }];
      ev.push(c.lockBack ? { t: tStop, type: 'lockback' } : { t: tBattery, type: 'battery' });
      return ev;
    }
    if (c.mode === 'release') return [{ t: RELEASE_D, type: 'battery' }];
    if (c.mode === 'dry') return [{ t: -2.5, type: c.strikerFall ? 'dryclick' : 'deadtrigger' }];
    return [];
  };
  const timeline = (c) => c.mode === 'release' ? { start: -2, end: RELEASE_D + 4 } : c.mode === 'dry' ? { start: -40, end: 45 } : { start: -40, end: 55 };


  // which gesture each part answers to
  const actionFor = (part) => ({ slide: 'rack', sights: 'rack', extractor: 'rack', trigger: 'trigger', slidestop: 'slidestop', magcatch: 'magcatch' })[part] || null;
  const hints = { rack: 'גרור לאחור: דריכה / בדיקת בית בליעה', trigger: 'לחיצה: ירי', slidestop: 'לחיצה: שחרור המחלק', magcatch: 'לחיצה: שחרור המחסנית' };

  const api = {
    explode: 0, labelAnchors,
    id: 'pistol', name: 'אקדח 9 מ״מ', hud: 'STRIKER 9×19 · SHORT RECOIL', title: 'אקדח חצי־אוטומטי, מנגנון נוקר',
    desc: 'אקדח פולימר במידות גלוק 17 (דור 5). פועל ברתע קצר עם קנה נוטה, ויורה באמצעות נוקר דרוך חלקית. אפשר לסובב אותו באצבע, לגרור את המחלק כדי לדרוך, וללחוץ על ההדק כדי לירות.',
    root, ball, capacity: CAP, specs, parts, phases, events, timeline, pose, setMagOut, manual, actionFor, hints, slideAxis,
    muzzleWorld, boreDir, ejectCase: chamberRound, travel: TRAVEL, stopPos: STOP,
    slideS: (t) => sFire(t, false), slideMax: TRAVEL, cycleEnd: tBattery,
    ejectVel: () => new THREE.Vector3(-1.2 + Math.random() * 0.6, 2.6 + Math.random() * 0.8, 4.2 + Math.random() * 1.2),
    camera: { target: new THREE.Vector3(-15, -45, 0), pos: new THREE.Vector3(70, 45, 320) },
    grip: new THREE.Vector3(-80, -60, 0), targetDist: 7000, flip: 0.16, cyclicAuto: false, interactive: true,
    labels: { s: 'מחלק' },
  };
  return api;
}
