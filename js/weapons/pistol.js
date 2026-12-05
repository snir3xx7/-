import * as THREE from '../../vendor/three.module.min.js';
import { profile, rod, lathe, springGeom, setLen, cartridge, CART, ease, seg, clamp, lerp, csg, box, cyl, shape, prismX } from '../geom.js';
import { solveBallistics } from '../ballistics.js';
import { polymerFrame, gripPanelMaterial } from '../materials.js';

// ─────────────────────────────────────────────────────────────────────────────
// Parametric semi-automatic pistol (mm). One builder, several real-world layouts:
//   firing:  striker (pre-cocked)  |  hammer, single action  |  hammer, DA/SA
//   locking: Browning tilting barrel | falling locking block (straight barrel) | straight blowback
// Axes: +X toward the muzzle, +Y up, +Z = the pistol's right side (ejection side).
// Bore axis y = 0; breech face in battery at x = BF.
//
// Modelling: each housing starts as a side silhouette (extruded) intersected with
// its cross-section (prism), then machined with boolean cuts.
// ─────────────────────────────────────────────────────────────────────────────

const BF = -26;
const D2R = Math.PI / 180;

// Published / nominal figures (see README for sources). Velocities are typical factory loads.
export const PISTOL_SPECS = {
  pistol: {
    name: 'אקדח 9 מ״מ', short: 'נוקר 9 מ״מ', chip: '9×19', hud: 'STRIKER 9×19 · SHORT RECOIL', title: 'אקדח חצי־אוטומטי, מנגנון נוקר',
    desc: 'אקדח פולימר במידות גלוק 17 (דור 5). פועל ברתע קצר עם קנה נוטה, ויורה באמצעות נוקר דרוך חלקית.',
    cart: 'p9', barrel: 114.6, SR: -97.5, SH: 12.75, top: 15.2, sh: 10.4, tw: 9.2, round: false, rOut: 6.7,
    firing: 'striker', trig: 'striker', lock: 'tilt', travel: 38, cap: 17, stack: 2, grip: 22, TX: -12, GB: -55.5, YB: -126,
    dcBack: 14.5, fh: 13.2, gh: 15.25, frame: 'polymer', rail: true, frontSerr: true, safety: null,
    v: 375, mass: 0.008, flip: 0.16, specsExtra: [['אורך כולל', '202 מ״מ'], ['משקל (ריק)', '≈630 ג׳']],
  },
  compact: {
    name: 'אקדח קומפקטי 9 מ״מ', short: 'קומפקטי', chip: '9×19', hud: 'STRIKER 9×19 · COMPACT', title: 'אקדח קומפקטי, מנגנון נוקר',
    desc: 'גרסה קומפקטית בסגנון גלוק 19 (דור 5): קנה של 102 מ״מ, אורך כולל 185 מ״מ, גובה 128 מ״מ ומחסנית של 15. המנגנון זהה לגדול, אבל מחלק קצר וידית קצרה יותר.',
    cart: 'p9', barrel: 102, SR: -97.5, SH: 12.75, top: 15.2, sh: 10.4, tw: 9.2, round: false, rOut: 6.7,
    firing: 'striker', trig: 'striker', lock: 'tilt', travel: 36, cap: 15, stack: 2, grip: 22, TX: -12, GB: -55.5, YB: -113,
    dcBack: 14.5, fh: 13.2, gh: 15.25, frame: 'polymer', rail: true, frontSerr: true, safety: null,
    v: 360, mass: 0.008, flip: 0.19, specsExtra: [['אורך כולל', '185 מ״מ'], ['גובה', '128 מ״מ']],
  },
  m1911: {
    name: 'אקדח 1911 קליבר ‎.45', short: '1911', chip: '.45 ACP', hud: 'HAMMER SA · .45 ACP · LINK', title: 'אקדח 1911, פטיש בפעולה יחידה',
    desc: 'האקדח של ג׳ון בראונינג משנת 1911: גוף פלדה, קנה של 5 אינץ׳ (127 מ״מ), 7 כדורים בשורה אחת. פטיש חיצוני בפעולה יחידה (SA), נצרת אגודל ונצרת כף יד. הקנה נוטה בעזרת חוליה מתנדנדת.',
    cart: 'acp45', barrel: 127, SR: -101, SH: 11.7, top: 13.8, sh: 7.5, tw: 6.0, round: true, rOut: 7.3,
    firing: 'hammer', trig: 'SA', lock: 'tilt', travel: 42, cap: 7, stack: 1, grip: 18, TX: -14, GB: -52, YB: -121,
    dcBack: 24, fh: 11.2, gh: 11.2, frame: 'steel', grips: 'wood', rail: false, frontSerr: false, safety: 'thumb',
    v: 251, mass: 0.0149, flip: 0.25, specsExtra: [['אורך כולל', '216 מ״מ'], ['משקל (ריק)', '≈1,100 ג׳']],
  },
  m92: {
    name: 'אקדח DA/SA עם גוש נעילה', short: 'DA/SA 9 מ״מ', chip: '9×19', hud: 'HAMMER DA/SA · FALLING BLOCK', title: 'אקדח פטיש DA/SA, גוש נעילה נופל',
    desc: 'בסגנון ברטה 92FS: קנה 125 מ״מ, אורך 217 מ״מ, מחלק פתוח מלמעלה. הקנה לא נוטה: גוש נעילה מתחתיו נופל ומשחרר אותו. פטיש בפעולה כפולה/יחידה (DA/SA) ומפרק פטיש על המחלק.',
    cart: 'p9', barrel: 125, SR: -106, SH: 13, top: 13.8, sh: 7, tw: 5.5, round: true, rOut: 7.0, openTop: true,
    firing: 'hammer', trig: 'DASA', lock: 'block', travel: 40, cap: 15, stack: 2, grip: 20, TX: -10, GB: -56, YB: -122,
    dcBack: 12, fh: 14, gh: 14, frame: 'steel', grips: 'black', rail: false, frontSerr: false, safety: 'decocker',
    v: 380, mass: 0.008, flip: 0.14, specsExtra: [['אורך כולל', '217 מ״מ'], ['משקל (ריק)', '≈950 ג׳']],
  },
  ppk: {
    name: 'אקדח כיס ‎.380 בלובאק', short: '‎.380 כיס', chip: '.380 ACP', hud: 'HAMMER DA/SA · BLOWBACK · .380', title: 'אקדח כיס, הדף פשוט (Blowback)',
    desc: 'בסגנון וולטר PPK: קנה קבוע של 83 מ״מ, הקפיץ המחזיר מלופף סביב הקנה, ואין נעילה בכלל. הקליבר החלש (‎.380) מאפשר למסת המחלק ולקפיץ לבדם להחזיק את הבריח סגור.',
    cart: 'acp380', barrel: 83, SR: -93, SH: 11, top: 12, sh: 6.5, tw: 5, round: true, rOut: 6.2, coax: true,
    firing: 'hammer', trig: 'DASA', lock: 'blowback', travel: 31, cap: 7, stack: 1, grip: 15, TX: -16, GB: -47, YB: -86,
    dcBack: 3, fh: 11.4, gh: 11.4, frame: 'steel', grips: 'black', rail: false, frontSerr: false, safety: 'decocker',
    v: 270, mass: 0.0062, flip: 0.14, specsExtra: [['אורך כולל', '155 מ״מ'], ['משקל (ריק)', '≈590 ג׳']],
  },
};

export function createPistol(M, xr, id = 'pistol') {
  const P = PISTOL_SPECS[id];
  const C = CART[P.cart];
  const OAL = C.len, rimR = C.casePts[1][1], boreR = C.bulletPts[1][1];
  const MUZ = BF + P.barrel, SF = MUZ - 0.1, SR = P.SR, SH = P.SH, TOP = P.top;
  const TRAVEL = P.travel, STOP = TRAVEL - 1.5, EJECT_S = TRAVEL * 0.68, STRIP_S = TRAVEL * 0.9;
  const COCK_S = P.firing === 'hammer' ? 10 : 6;
  const UNLOCK_A = 3, UNLOCK_B = 5.5, PIVOT = MUZ - 3.6, TILT = P.lock === 'tilt' ? 3 / (PIVOT - BF) : 0;
  const GRIP = P.grip * D2R, TG = Math.tan(GRIP);
  const DY = P.stack === 2 ? 5.3 : 2 * rimR + 0.3, TOP_REAR_X = BF - 4 - OAL, TOP_Y = -(rimR + 7.5), CAP = P.cap;
  const hoodEnd = BF + OAL + 8.3, hoodHalf = P.rOut + 0.6;
  const hoodTop = P.lock === 'tilt' ? TOP - 0.95 : P.rOut + 1.2;
  const RY = -(P.rOut + 9.8);                            // recoil-spring axis (under the barrel)
  const coax = !!P.coax;
  const noseY = coax ? -12 : RY - 5, noseX = SF - 44.5;
  const TX = P.TX, GB = P.GB, YB = P.YB, DC = SF - P.dcBack, FH = P.fh;
  const hammer = P.firing === 'hammer';
  const FS = [TX - 27, GB - 4.5];                        // top of the front strap
  const fx = y => FS[0] - (FS[1] - y) * TG;              // front-strap line
  const BTX = SR + 0.5, xb = y => BTX - (-48 - y) * TG;  // back-strap line
  const tangExt = hammer ? 7 : 0;

  const ball = solveBallistics({ mass: P.mass, bore: boreR * 2, travel: P.barrel - C.caseLen + 2.5, vMuzzle: P.v, tp: 0.00011, a: 1.6 });
  const tE = ball.tExit;

  // per-pistol materials (so finishes are independent)
  const slideMat = M.slide.clone();
  const gripPanel = [[fx(-64) - 3.4, -64], [fx(YB + 14) - 1, YB + 14], [xb(YB + 14) + 5.9, YB + 14], [xb(-72) + 2.7, -72], [xb(-52) + 1.6, -52], [FS[0] - 11, -52]];
  const frameMat = P.frame === 'polymer' ? polymerFrame(gripPanel) : (() => { const m = M.slide.clone(); m.roughnessMap = null; m.roughness = 0.38; m.color.setHex(P.grips === 'wood' ? 0x2b2d31 : 0x1d1e21); return m; })();

  const root = new THREE.Group(); root.name = id;
  const R = (geo, mat, part, opt = {}) => { const m = new THREE.Mesh(geo, mat); m.castShadow = m.receiveShadow = true; m.userData.part = part; xr.add(m, opt); return m; };

  // ═══ Slide ═══════════════════════════════════════════════════════════════
  const slide = new THREE.Group(); root.add(slide);
  {
    const sideCmd = coax
      ? [['m', SR, -12], ['l', SF - 5, -12], ['q', SF, -12, SF, -7]]
      : [['m', SR, -12], ['l', noseX, -12], ['l', noseX + 0.5, noseY], ['l', SF - 6, noseY], ['q', SF, noseY, SF, noseY + 6.5]];
    sideCmd.push(['l', SF, TOP - 4.7], ['q', SF, TOP - 1.7, SF - 3, TOP], ['l', SR + 2, TOP], ['q', SR, TOP, SR, TOP - 2.2]);
    const slab = profile(shape(sideCmd), 2 * SH, { bevel: 0.7, curveSegs: 2, curveSegments: 10 });
    // cross-section: flat sides + chamfered (striker) or rounded (classic) top
    let xsPts;
    if (P.round) {
      xsPts = [[-SH - 1, -30], [SH + 1, -30], [SH + 1, P.sh]];
      for (let i = 1; i <= 8; i++) { const a = i / 8 * Math.PI / 2; xsPts.push([P.tw + (SH + 1 - P.tw) * Math.cos(a), P.sh + (TOP + 0.2 - P.sh) * Math.sin(a)]); }
      xsPts.push([-P.tw, TOP + 0.2]);
      for (let i = 7; i >= 0; i--) { const a = i / 8 * Math.PI / 2; xsPts.push([-(P.tw + (SH + 1 - P.tw) * Math.cos(a)), P.sh + (TOP + 0.2 - P.sh) * Math.sin(a)]); }
    } else xsPts = [[-SH - 1, -30], [SH + 1, -30], [SH + 1, P.sh], [P.tw, TOP + 0.2], [-P.tw, TOP + 0.2], [-SH - 1, P.sh]];
    const xs = prismX(xsPts, SR - 3, SF + 4);
    const pk = hoodHalf + 0.4, sw = SH - 2.55;
    const ops = [
      ['&', xs],
      ['-', box(SR + 0.5, coax ? SF - 6 : noseX, -13, -10.4, -sw, sw)],            // underside channel between the rails
      ['-', box(BF, hoodEnd, -32, P.lock === 'tilt' ? TOP - 0.5 : hoodTop + 0.6, -pk, pk)],  // barrel-hood pocket
      ['-', box(hoodEnd, SF - 4.5, -32, P.rOut + 0.9, -(P.rOut + 0.5), P.rOut + 0.5)], // barrel tunnel
      ['-', cyl('x', SF - 8, SF + 6, P.rOut + 0.25, 0, 0, 40)],                       // muzzle opening
      ['-', box(BF - 1, hoodEnd, 1.2, 22, -4.2, 22)],                                  // ejection port (top + right wall)
      ['-', cyl('x', SR + (hammer ? -2 : 2), BF - 3, hammer ? 2.4 : 3.4, 0, 0, 24)],   // striker / firing-pin channel
      ['-', cyl('x', BF - 4, BF + 0.2, 1.3, 0, 0, 16)],                                // firing-pin hole in the breech face
      ['-', box(BF - 20.5, BF + 2, -0.4, 3.9, SH - 1.15, SH + 1.3)],                   // extractor slot (right)
    ];
    if (!coax) ops.push(['-', cyl('x', SF - 8, SF + 6, hammer ? 4.6 : 2.4, RY, 0, 32)]);   // guide-rod tip / spring-plug hole
    if (P.openTop) ops.push(['-', box(BF + 2, SF - 17, 3.4, 30, -(P.rOut + 0.9), P.rOut + 0.9)]);
    if (!hammer) ops.push(['-', box(SR + 13.5, BF - 1, -14, -1, -1.7, 1.7)]);          // striker-lug slot
    if (hammer) ops.push(['-', box(SR - 2, SR + 8, -14, -4, -4, 4)]);                   // hammer clearance
    const serrTop = P.round ? P.sh : P.sh + 0.8;
    for (let i = 0; i < 9; i++) for (const z of [1, -1])                // rear cocking serrations
      ops.push(['-', box(SR + 4.3 + i * 2.55, SR + 5.5 + i * 2.55, -9, serrTop, z * (SH - 0.5) - 2, z * (SH - 0.5) + 2)]);
    if (P.frontSerr) for (let i = 0; i < 6; i++) for (const z of [1, -1])
      ops.push(['-', box(SF - 38.5 + i * 2.55, SF - 37.3 + i * 2.55, -9, serrTop, z * (SH - 0.5) - 2, z * (SH - 0.5) + 2)]);
    slide.add(R(csg(slab, ops), slideMat, 'slide', { xr: 'shell', sys: 'lock', cut: true }));
    if (!hammer) {   // rear cover plate
      const plate = R(profile([[-0.5, -8.5], [0.5, -8.5], [0.5, 10], [-0.5, 10]], 15, { bevel: 0.4 }), M.polymer2, 'slide', { xr: 'shell', sys: 'lock' });
      plate.position.set(SR - 0.1, 0, 0); slide.add(plate);
    }
    // front sight: post + white dot
    slide.add(R(profile([[SF - 12, TOP - 0.6], [SF - 5, TOP - 0.6], [SF - 5.9, TOP + 5.4], [SF - 10.9, TOP + 5.4]], 3.4, { bevel: 0.3 }), M.dark, 'sights', { sys: 'body' }));
    const dot = R(new THREE.CylinderGeometry(0.85, 0.85, 0.4, 16), M.white, 'sights', { sys: 'body' }); dot.rotation.z = Math.PI / 2; dot.position.set(SF - 11.15, TOP + 3.7, 0); slide.add(dot);
    // rear sight: base + U notch with a white outline
    const rsShape = shape([['m', -8, 0], ['l', 8, 0], ['l', 7.2, 6.2], ['l', 2.2, 6.2], ['l', 2.2, 3.6], ['q', 2.2, 1.4, 0, 1.4], ['q', -2.2, 1.4, -2.2, 3.6], ['l', -2.2, 6.2], ['l', -7.2, 6.2]]);
    const rsG = profile(rsShape, 6, { bevel: 0.35, curveSegments: 10 }); rsG.rotateY(Math.PI / 2);
    const rs = R(rsG, M.dark, 'sights', { sys: 'body' }); rs.position.set(SR + 8 + (hammer ? 4 : 0), TOP - 0.1, 0); slide.add(rs);
    const uG = new THREE.TorusGeometry(2.2, 0.32, 8, 20, Math.PI); uG.rotateZ(Math.PI); uG.rotateY(Math.PI / 2);
    const u = R(uG, M.white, 'sights', { sys: 'body' }); u.position.set(SR + 4.9 + (hammer ? 4 : 0), TOP - 0.1 + 3.6, 0); slide.add(u);
  }

  // striker (or floating firing pin) inside the slide; tip at local x = 0
  const striker = new THREE.Group(); slide.add(striker);
  const pinLen = BF - SR - 3;
  if (!hammer) {
    striker.add(R(lathe([[-55, 0], [-55, 2.2], [-22, 2.2], [-21, 3.3], [-18, 3.3], [-17, 2.6], [-4, 2.6], [-3, 1.2], [0, 1.0], [0, 0]]), M.steel, 'striker', { sys: 'fire' }));
    const sLug = R(new THREE.BoxGeometry(3.4, 11, 2.6), M.steel, 'striker', { sys: 'fire' }); sLug.position.set(-30, -7.5, 0); striker.add(sLug);
  } else {
    striker.add(R(lathe([[-pinLen, 0], [-pinLen, 2.0], [-12, 2.0], [-11, 1.4], [-1, 1.4], [-0.6, 1.0], [0, 0.9], [0, 0]]), M.steel, 'striker', { sys: 'fire' }));
  }
  const sSpring = R(springGeom(hammer ? 10 : 16, hammer ? 1.7 : 2.2, hammer ? 0.28 : 0.35), M.spring, 'striker', { sys: 'spring' }); slide.add(sSpring);
  const plunger = R(rod(6, 1.5, 12), M.steel, 'fpsafety', { sys: 'fire' }); plunger.rotation.z = Math.PI / 2; plunger.position.set(SR + 57.5, -9.5, 0); slide.add(plunger);
  const exA = R(profile(shape([['m', BF - 20, -0.2], ['l', BF - 0.2, -0.2], ['l', BF + 1.4, 1.6], ['l', BF - 0.2, 3.7], ['l', BF - 20, 3.7]]), 1.6, { bevel: 0.25 }), M.steel, 'extractor', { sys: 'feed' });
  exA.position.z = SH - 0.2; slide.add(exA);
  slide.add(R(box(BF - 0.4, BF + 1.2, 0, 3.4, rimR + 0.6, SH - 0.75), M.steel, 'extractor', { sys: 'feed' }));
  // slide-mounted safety / decocker levers (both sides)
  const decock = new THREE.Group(); slide.add(decock);
  if (P.safety === 'decocker') {
    for (const z of [-1, 1]) {
      const lv = R(profile(shape([['m', 3.2, -1.8], ['q', 4.6, 2.6, 1, 3.6], ['l', -9, 6], ['q', -12, 6.4, -11.4, 3.8], ['l', -2, -0.2], ['q', 0, -4, 3.2, -1.8]]), 1.8, { bevel: 0.4, curveSegments: 8 }), M.dark, 'safety', { sys: 'fire' });
      lv.position.z = z * (SH + 0.7); decock.add(lv);
    }
    decock.position.set(SR + 15, 2.5, 0);
  }

  // ═══ Barrel ══════════════════════════════════════════════════════════════
  const barrelPivot = new THREE.Group(); root.add(barrelPivot);
  const barrel = new THREE.Group(); barrel.position.x = -PIVOT; barrelPivot.add(barrel);
  {
    const bot = -(P.rOut + 0.3);
    const hoodOps = [];
    if (P.lock === 'tilt') hoodOps.push(['+', profile([[BF + 5, bot - 6.5], [BF + 21, bot - 6.5], [BF + 23.5, bot], [BF + 3, bot]], 8, { bevel: 0.5 })]);   // locking lug / link lug
    if (P.lock === 'block') hoodOps.push(['+', box(BF + 6, BF + 22, -3, 3, -hoodHalf - 1.6, hoodHalf + 1.6)]);                                          // side locking lugs
    hoodOps.push(['-', cyl('x', BF - 1, BF + C.caseLen + 0.15, rimR + 0.05, 0, 0, 40)]);   // chamber
    hoodOps.push(['-', cyl('x', BF + C.caseLen, hoodEnd + 1, boreR, 0, 0, 32)]);          // bore
    hoodOps.push(['-', box(-3, 3, -3, 3, -4, 4), [BF, -rimR - 0.6, 0], [0, 0, Math.PI / 4]]);   // feed ramp
    const hood = csg(profile([[BF, bot], [hoodEnd, bot], [hoodEnd, P.rOut + 0.3], [hoodEnd - 6, hoodTop], [BF, hoodTop]], 2 * hoodHalf, { bevel: 0.7 }), hoodOps);
    barrel.add(R(hood, M.barrel, 'barrel', { xr: 'glass', sys: 'lock', cut: true }));
    barrel.add(R(lathe([[hoodEnd, boreR], [hoodEnd, P.rOut], [MUZ - 1, P.rOut], [MUZ, P.rOut - 0.8], [MUZ, boreR + 0.6], [MUZ - 0.6, boreR], [hoodEnd, boreR]], 40), M.barrel, 'barrel', { xr: 'glass', sys: 'lock', cut: true }));
  }
  // falling locking block (under the chamber) — rotates down to free the barrel
  const lockFall = new THREE.Group(); lockFall.position.set(BF + 24, -(P.rOut + 1), 0); barrel.add(lockFall);
  if (P.lock === 'block') lockFall.add(R(profile([[-20, -1], [-2, -1], [0, -4], [-4, -7.5], [-18, -7.5], [-21, -4]], 2 * hoodHalf + 6, { bevel: 0.5 }), M.steel, 'lockblock', { sys: 'lock' }));

  // ═══ Recoil spring ═══════════════════════════════════════════════════════
  const rsa = new THREE.Group(); root.add(rsa);
  let rSpring;
  if (!coax) {
    const rodM = R(rod(SF - 4.5 - (BF + 23), 1.9, 16), M.steel, 'spring', { sys: 'spring' }); rodM.position.set(BF + 23, RY, 0); rsa.add(rodM);
    const rBase = R(lathe([[-8, 0], [-8, 4.2], [-3, 4.2], [-3, 2.5], [0, 2.5], [0, 0]], 24), M.polymer2, 'spring', { sys: 'spring' }); rBase.position.set(BF + 26, RY, 0); rsa.add(rBase);
    rSpring = R(springGeom(14, 4.6, 0.55), M.spring, 'spring', { sys: 'spring' }); rSpring.position.set(0, RY, 0); root.add(rSpring);
  } else {
    rSpring = R(springGeom(12, P.rOut + 1.3, 0.7), M.spring, 'spring', { sys: 'spring' }); root.add(rSpring);
  }

  // ═══ Frame ═══════════════════════════════════════════════════════════════
  {
    const top = coax ? [['l', DC - 3, -12], ['q', DC, -12, DC, -15]] : [['l', noseX - 4, -12], ['l', noseX - 1, -21.8]];
    const fCmd = [
      ['m', DC, -21.8], ['l', DC, -27.2], ['q', DC, -30, DC - 3, -30], ['l', TX + 28, -30],
      ['q', TX + 26, -30, TX + 25.6, -32.5], ...(P.round ? [['q', TX + 27, GB + 1, TX + 13, GB]] : [['l', TX + 24.3, GB + 7], ['q', TX + 23.6, GB, TX + 16, GB]]), ['l', TX - 18, GB],
      ['q', TX - 25, GB, FS[0], FS[1]], ['l', fx(YB + 8.5), YB + 8.5], ['q', fx(YB + 5) - 1.3, YB + 5, fx(YB + 2.7) - 3, YB + 2.7], ['q', fx(YB) - 3.4, YB, fx(YB) - 7.4, YB],
      ['l', xb(YB + 5) + 4.5, YB], ['q', xb(YB + 5) - 0.8, YB, xb(YB + 5), YB + 5], ['q', xb((YB - 43) / 2) - 2.6, (YB - 43) / 2, BTX, -48],
      ['q', BTX + 6.5, -34, BTX + 4.5, -27.5], ['q', BTX + 2, -20.5, BTX - 5.5 - tangExt, -16.6], ['q', BTX - 9.5 - tangExt, -14, BTX - 6 - tangExt, -12], ...top,
    ];
    const guard = [['m', TX + 19, -32.5], ...(P.round ? [['q', TX + 20.5, GB + 7, TX + 12, GB + 6]] : [['l', TX + 18.3, GB + 10], ['q', TX + 18, GB + 6, TX + 14, GB + 6]]), ['l', TX - 14, GB + 6], ['q', TX - 19.5, GB + 6, TX - 20, GB + 11.5], ['l', TX - 20, -34.5], ['q', TX - 20, -31, TX - 16.5, -31], ['l', TX + 16.5, -31], ['q', TX + 19, -31, TX + 19, -32.5]];
    const frameSlab = profile(shape(fCmd, [guard]), 2 * FH, { bevel: P.frame === 'polymer' ? 2.4 : 1.4, curveSegs: 4, curveSegments: 12 });
    const ops = [];
    if (P.gh > FH) {
      const gripShape = shape([['m', fx(-52), -52], ['l', fx(YB + 10), YB + 10], ['q', fx(YB + 5) - 2, YB + 5, fx(YB + 3.5) - 6, YB + 3.5], ['l', xb(YB + 4) + 2.5, YB + 3.5], ['q', xb(YB + 4) - 0.5, YB + 4, xb(YB + 8) + 1.8, YB + 8], ['q', xb((YB - 42) / 2) - 1, (YB - 42) / 2, xb(-50) + 1.8, -50], ['q', xb(-40) + 4, -40, xb(-38) + 2, -38], ['l', FS[0] - 11, -38]]);
      ops.push(['+', profile(gripShape, 2 * P.gh, { bevel: 3.4, curveSegs: 5, curveSegments: 12 })]);
    }
    const mzW = (P.stack === 2 ? 22 : 2 * rimR + 3.4) + 1.6;
    const mwTop = BF - 0.8, mwRear = mwTop - (OAL + 8.1), mwBot = YB - 14;
    ops.push(['-', profile([[mwTop, -8], [mwRear, -8], [mwRear - (mwBot + 8) * -TG, mwBot], [mwTop - (mwBot + 8) * -TG, mwBot]], mzW, { bevel: 0 })]);   // magazine well
    ops.push(['-', box(SR + 25.5, TX + 44, -25.5, -10, -(FH - 3.6), FH - 3.6)]);   // mechanism cavity
    ops.push(['-', box(TX - 7, TX + 7, -33, -20, -3.4, 3.4)]);                       // trigger slot
    if (hammer) ops.push(['-', box(SR - 16, SR + 8, -26, 2, -3.8, 3.8)]);           // hammer slot
    if (P.rail) {
      ops.push(['-', box(DC - 28, DC + 2, -27.6, -25.3, 11.4, 22)], ['-', box(DC - 28, DC + 2, -27.6, -25.3, -22, -11.4)]);
      ops.push(['-', box(DC - 16.5, DC - 11.5, -32, -26.3, -22, 22)]);
    }
    if (!coax) ops.push(['-', box(noseX - 1, DC + 2, -23, -21, -10.5, 10.5)]);
    root.add(R(csg(frameSlab, ops), frameMat, 'frame', { xr: 'shell', sys: 'body', cut: true }));
    for (const [x, y] of [[TX, -23], [TX + 14, -19], [SR + 37.5, -19]]) root.add(R(cyl('z', -FH - 0.25, FH + 0.25, 1.55, x, y, 20), M.steel, 'frame', { sys: 'body' }));
    // grip panels (classic pistols)
    if (P.grips) {
      const gm = gripPanelMaterial(P.grips);
      const pts = [[fx(GB - 6) - 2.5, GB - 6], [fx(YB + 9) - 1.5, YB + 9], [xb(YB + 9) + 3.5, YB + 9], [xb(-44) + 3.5, -44], [xb(-38) + 6, -36], [FS[0] - 8, -36]];
      for (const z of [-1, 1]) { const pn = R(profile(pts, 3, { bevel: 0.9, curveSegs: 3 }), gm, 'grips', { xr: 'shell', sys: 'body', cut: true }); pn.position.z = z * (FH + 0.9); root.add(pn); }
      for (const z of [-1, 1]) for (const yy of [GB - 12, YB + 18]) { const sc = R(cyl('z', -0.6, 0.6, 1.6, fx(yy) - 10, yy, 16), M.steel, 'grips', { sys: 'body' }); sc.position.z = z * (FH + 2.5); root.add(sc); }
    }
  }
  // takedown lever (striker pistols)
  const tdl = new THREE.Group(); tdl.position.set(TX + 4, -14.8, 0); root.add(tdl);
  if (!hammer) for (const z of [-1, 1]) { const t = R(profile(shape([['m', -3.2, -2], ['l', 3.2, -2], ['l', 2.6, 2.2], ['l', -2.6, 2.2]]), 1.5, { bevel: 0.3 }), M.steel, 'frame', { sys: 'lock' }); t.position.z = z * (FH + 0.5); tdl.add(t); }
  // locking block insert (tilting barrels cam on it)
  const lockBlock = R(box(TX - 2, TX + 10, -21.5, -13.6, -6, 6), M.steel, 'lockblock', { sys: 'lock' }); root.add(lockBlock);
  lockBlock.visible = P.lock === 'tilt';
  // trigger housing / sear group comes out as one unit
  const housing = new THREE.Group(); root.add(housing);
  if (!hammer) housing.add(R(box(SR + 23.5, SR + 47.5, -26, -13, -7, 7), M.steel, 'housing', { sys: 'fire' }));
  else housing.add(R(box(SR + 1, SR + 15, -28, -20, -4, 4), M.steel, 'housing', { sys: 'fire' }));
  housing.add(R(box(SR + 45, SR + 48, -13, -4, -4.3, -2.1), M.steel, 'ejector', { sys: 'feed' }));
  housing.add(R(box(SR + 36, SR + 43, -19, -13, -5.4, -4.4), M.steel, 'tbar', { sys: 'fire' }));
  // slide stop (ambidextrous on striker pistols, left only on the classics)
  const slideStop = new THREE.Group(); root.add(slideStop);
  for (const z of hammer ? [-1] : [-1, 1]) {
    const l = R(profile(shape([['m', TX - 15, -15.2], ['l', TX + 2, -15.2], ['q', TX + 4, -15.2, TX + 4, -13.2], ['l', TX + 4, -12.4], ['l', TX - 9, -12.4], ['q', TX - 12, -11.6, TX - 15, -12.8]]), 1.6, { bevel: 0.35 }), M.steel, 'slidestop', { sys: 'lock' });
    l.position.z = z * (FH + 0.65); slideStop.add(l);
  }
  // magazine catch (left side, behind the trigger guard)
  const mcx = TX - 23.5, mcy = GB + 15.7;
  const magCatch = R(profile(shape([['m', mcx + 1.2, mcy - 4.75], ['l', mcx + 4.2, mcy - 4.75], ['q', mcx + 5.4, mcy - 4.75, mcx + 5.4, mcy - 3.25], ['l', mcx + 5.4, mcy + 3.25], ['q', mcx + 5.4, mcy + 4.75, mcx + 4.2, mcy + 4.75], ['l', mcx - 1.2, mcy + 4.75], ['q', mcx - 2.4, mcy + 4.75, mcx - 2.4, mcy + 3.25], ['l', mcx - 2.4, mcy - 3.25], ['q', mcx - 2.4, mcy - 4.75, mcx + 1.2, mcy - 4.75]]), 1.6, { bevel: 0.4 }), hammer ? M.steel : M.polymer2, 'magcatch', { sys: 'feed' });
  magCatch.position.z = -FH - 0.7; root.add(magCatch);
  // 1911 thumb safety (left)
  const thumb = new THREE.Group(); thumb.position.set(SR + 13, -15.5, -FH - 0.9); root.add(thumb);
  if (P.safety === 'thumb') thumb.add(R(profile(shape([['m', -3.5, -2.5], ['q', 0, -4.5, 3, -2.4], ['l', 16, -1], ['q', 19, 0.2, 16.5, 2.6], ['l', 2, 3.2], ['q', -4.5, 3.4, -3.5, -2.5]]), 1.8, { bevel: 0.5, curveSegments: 8 }), M.steel, 'safety', { sys: 'fire' }));

  // ═══ Hammer + mainspring ═══════════════════════════════════════════════
  const hamPivot = new THREE.Group(); hamPivot.position.set(SR - 4.6, -17, 0); root.add(hamPivot);
  const mainspring = hammer ? R(springGeom(9, 2.6, 0.45, 40), M.spring, 'hammer', { sys: 'spring' }) : null;
  if (hammer) {
    const hs = P.safety === 'thumb'
      ? [['m', 4.5, -2], ['l', 4.5, 8], ['q', 5, 14, 4, 19], ['l', 1.5, 21.5], ['l', -4, 24.5], ['q', -8.5, 27, -10.5, 23.5], ['q', -10, 21, -6.5, 19], ['q', -4.5, 17, -4.5, 12], ['l', -4.5, -2], ['q', 0, -6.5, 4.5, -2]]
      : [['m', 4.5, -2], ['l', 4.5, 8], ['q', 5, 14, 4, 20], ['l', 0.5, 22.5], ['l', -7, 26.5], ['q', -11.5, 28.5, -12, 24.5], ['l', -8, 21], ['q', -4.5, 18, -4.5, 12], ['l', -4.5, -2], ['q', 0, -6.5, 4.5, -2]];
    hamPivot.add(R(profile(shape(hs, [[['m', 1.3, 0], ['q', 1.3, 1.3, 0, 1.3], ['q', -1.3, 1.3, -1.3, 0], ['q', -1.3, -1.3, 0, -1.3], ['q', 1.3, -1.3, 1.3, 0]]]), 6.4, { bevel: 0.6, curveSegments: 8 }), M.steel, 'hammer', { sys: 'fire' }));
    root.add(mainspring);
  }

  // ═══ Trigger + trigger bar ═══════════════════════════════════════════════
  const trigger = new THREE.Group(); trigger.position.set(TX, -23, 0); root.add(trigger);
  trigger.add(R(profile(shape([['m', -2.6, 2.6], ['l', 2.4, 2.6], ['q', 3.6, -6, 3.2, -11], ['q', 2.6, -18, -1.2, -21.6], ['q', -3.2, -22.6, -4, -20.8], ['q', -1.6, -17, -2.2, -11], ['q', -2.6, -6, -2.6, 2.6]]), 6.6, { bevel: 0.9, curveSegments: 10 }), P.trig === 'striker' ? M.polymer2 : M.steel, 'trigger', { sys: 'fire' }));
  if (P.trig === 'striker') {
    const tsafety = R(profile(shape([['m', -0.6, -6], ['l', 1.6, -6], ['q', 2.6, -12, 0.6, -17.4], ['l', -0.9, -16], ['q', 0.4, -11, -0.6, -6]]), 2, { bevel: 0.25 }), M.dark, 'trigger', { sys: 'fire' });
    tsafety.position.x = 0.9; trigger.add(tsafety);
  }
  const tSpring = R(springGeom(8, 1.2, 0.25, 10), M.spring, 'trigger', { sys: 'spring' }); tSpring.position.set(SR + 49.5, -14.5, 3); root.add(tSpring);
  const tbar = new THREE.Group(); root.add(tbar);
  tbar.add(R(box(SR + 38.5, TX + 1, -16, -14, -4, -2.8), M.steel, 'tbar', { sys: 'fire' }));
  tbar.add(R(box(SR + 38, SR + 42, -15.2, -12.5, -3.4, 3.4), M.steel, 'tbar', { sys: 'fire' }));

  // ═══ Magazine ════════════════════════════════════════════════════════════
  const mag = new THREE.Group(); root.add(mag);
  const magW = P.stack === 2 ? 22 : 2 * rimR + 3.4, magIW = magW - 2.8;
  {
    const mT = BF - 1.5, mR = mT - (OAL + 6.8), mB = YB + 5, dx = (mB + 8) * TG;
    const outer = profile([[mT, -8], [mR, -8], [mR + dx, mB], [mT + dx, mB]], magW, { bevel: 1.2, curveSegs: 2 });
    const body = csg(outer, [
      ['-', profile([[mT - 2.1, -6], [mR + 2.1, -6], [mR + 2.1 + (mB + 6.6) * TG, mB + 1.6], [mT - 2.1 + (mB + 6.6) * TG, mB + 1.6]], magIW, { bevel: 0 })],
      ['-', box(mR + 8, mT - 8, -10, -5, -magIW / 2 + 1.2, magIW / 2 - 1.2)],
    ]);
    mag.add(R(body, M.magPoly, 'mag', { xr: 'glass', sys: 'feed', cut: true }));
    const fx0 = mT + dx + 2.2, rx0 = mR + dx - 1.4;
    const fp = shape([['m', fx0, mB + 0.5], ['l', rx0, mB + 0.5], ['q', rx0 - 2.5, mB, rx0 - 2.4, mB - 2.5], ['l', rx0 - 2, mB - 5], ['l', fx0 - 0.5, mB - 5], ['q', fx0 + 3, mB - 5, fx0 + 2.9, mB - 2.6], ['q', fx0 + 2.7, mB + 0.5, fx0, mB + 0.5]]);
    mag.add(R(profile(fp, magW + 3, { bevel: 1, curveSegments: 8 }), hammer ? M.steel : M.magPoly, 'mag', { xr: 'glass', sys: 'feed', cut: true }));
  }
  const follower = R(profile([[0, 0], [-(OAL + 1.3), 0], [-(OAL + 2.3), -4], [-1, -4]], magIW - 0.6, { bevel: 0.6 }), M.orange, 'mag', { sys: 'feed' }); mag.add(follower);
  const mSpring = R(springGeom(9, 7.5, 0.5), M.spring, 'mag', { sys: 'spring' });
  mSpring.rotation.z = Math.PI / 2 - GRIP; mSpring.scale.set(1, 1.7 * OAL / 29.7, magIW / 19.2 * 1.15); mag.add(mSpring);

  // ═══ Ammunition ══════════════════════════════════════════════════════════
  const mkRound = () => {
    const c = cartridge(C, M);
    c.traverse(o => { if (o.isMesh) { o.castShadow = true; o.userData.part = 'ammo'; xr.add(o, { sys: 'ammo' }); } });
    return c;
  };
  const magRounds = []; for (let i = 0; i < CAP; i++) { const r = mkRound(); mag.add(r); magRounds.push(r); }
  const chamberRound = mkRound(); root.add(chamberRound);
  const flyBullet = R(lathe(C.bulletPts), M.copper, 'ammo', { sys: 'ammo' }); root.add(flyBullet); flyBullet.visible = false;
  const rowPos = (L, out) => { out.x = TOP_REAR_X - L * DY * TG; out.y = TOP_Y - L * DY; return out; };

  // ═══ Kinematics ═══════════════════════════════════════════════════════════
  // slide travel vs time (ms): shaped on the 9 mm reference and scaled to this slide's travel
  const K = TRAVEL / 38;
  const tC0 = tE + 1.0, tCd = 7.6, tD0 = tC0 + tCd, tR0 = tD0 + 0.8, tRd = 10;
  const tBattery = tR0 + tRd;
  const sFire = (t, lockBack) => {
    if (t <= 0) return 0;
    let s;
    if (t <= tE) s = 1.6 * ball.bullet(t).x / ball.travel;
    else if (t <= tC0) s = 1.6 + 5.9 * (t - tE);
    else if (t <= tD0) { const u = t - tC0; s = 7.5 + 6.5 * u - 0.329 * u * u; }
    else if (t <= tR0) s = 38 - 0.4 * Math.sin(Math.PI * (t - tD0) / 0.8);
    else { const u = clamp((t - tR0) / tRd); s = 38 * (1 - Math.pow(u, 1.5)); return lockBack ? Math.max(STOP, s * K) : s * K; }
    return s * K;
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
  const COCKED = 0.95;
  const hamFromSlide = s => Math.min(1.12, s / 13);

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
    restTarget() { const m = this.m; return (m.magIn && m.mag === 0 && m.sMax >= STOP - 0.5) ? STOP : 0; },
    commit(st) {
      const m = this.m; if (!m) return;
      if (m.s <= 0.01) {
        if (m.armed) { st.chambered = true; st.mag = m.mag - 1; }
        else st.chambered = !!(m.item && !m.ejected);
        st.locked = false;
        st.cocked = m.cockedStart || m.sMax >= COCK_S;
      } else { st.locked = true; st.chambered = false; st.cocked = hammer; }
      this.m = null;
    },
  };

  const tmp = { x: 0, y: 0 };
  let magOutU = 0;
  const magAxis = new THREE.Vector2(Math.sin(GRIP), Math.cos(GRIP));
  const setMagOut = (u) => { magOutU = u; };

  function pose(t, c) {
    undoExplode();
    let s, pull = 0, rel, disc = false, showLock = false, ham = 0, pin = -1;
    let n0 = c.mag, feeding = false, item = null, fired = false, magIn = c.magIn !== false;
    const da = !!c.da;
    if (c.mode === 'manual' && manual.m) {
      const m = manual.m; s = m.s; n0 = m.mag; magIn = m.magIn;
      feeding = m.armed; item = m.item && !m.ejected ? 'live' : null;
      const ck = m.cockedStart || m.sMax >= COCK_S;
      rel = ck ? Math.min(0, -4.5 + s) : 0;
      ham = Math.max(ck ? COCKED : 0, hamFromSlide(s));
      showLock = m.magIn && m.mag === 0 && s >= STOP - 0.6;
    } else {
      if (c.mode === 'fire') s = sFire(t, c.lockBack);
      else if (c.mode === 'release') s = t <= 0 ? STOP : STOP * (1 - Math.pow(clamp(t / RELEASE_D), 1.5));
      else s = c.locked ? STOP : 0;
      fired = c.mode === 'fire';
      pull = trigPull(t, c);
      const fall = (t) => t < -2.5 ? (da ? COCKED * pull : COCKED) : t < 0 ? COCKED * (1 - ease.in(seg(t, -2.5, 0))) : 0;
      if (fired) {
        if (t < -2.5) rel = -4.5 - 2 * pull;
        else if (t < 0) rel = -6.5 + 6.5 * ease.in(seg(t, -2.5, 0));
        else if (t < tR0) rel = 0;
        else rel = c.lockBack ? 0 : Math.min(0, -4.5 + s);
        ham = t < 0 ? fall(t) : t < tD0 ? hamFromSlide(s) : Math.max(COCKED, hamFromSlide(s));
        pin = t >= 0 && t < 0.5 ? 0.6 : -1;
        disc = t > -2.5 && t < 40;
        feeding = c.feeds && t > tR0;
        item = t < tEject ? 'case' : null;
        showLock = c.lockBack && t >= tStop - 4;
      } else if (c.mode === 'release') {
        rel = Math.min(0, -4.5 + s); feeding = magIn && c.mag > 0; ham = Math.max(COCKED, hamFromSlide(s));
      } else if (c.mode === 'dry') {
        rel = c.strikerFall ? (t < -2.5 ? -4.5 - 2 * pull : 0) : 0; disc = true;
        ham = c.strikerFall ? fall(t) : (c.locked ? hamFromSlide(s) : c.cocked ? COCKED : 0);
        pin = c.strikerFall && t >= 0 && t < 0.6 ? 0.6 : -1;
        item = c.chambered && !c.locked ? 'live' : null; showLock = c.locked;
      } else if (c.mode === 'decock') {
        ham = COCKED * (1 - ease.in(seg(t, 1, 3.2))); rel = 0; item = c.chambered ? 'live' : null;
      } else if (c.mode === 'cock') {
        ham = COCKED * ease.inOut(seg(t, 0, 5)); rel = 0; item = c.chambered ? 'live' : null;
      } else {
        rel = c.locked || c.cocked === false ? 0 : -4.5; item = c.chambered && !c.locked ? 'live' : null; showLock = c.locked;
        ham = c.locked ? hamFromSlide(s) : c.cocked ? COCKED : 0;
      }
    }
    // barrel: locked to the slide for 3 mm, then unlocks (tilt / falling block) and stops; blowback: fixed
    const k = P.lock === 'blowback' ? 0 : ease.inOut(seg(s, UNLOCK_A, UNLOCK_B));
    const bOff = P.lock === 'blowback' ? 0 : -(Math.min(s, UNLOCK_A) + 1.5 * k), tilt = TILT * k;
    slide.position.x = -s;
    barrelPivot.position.set(PIVOT + bOff, 0, 0); barrelPivot.rotation.z = tilt;
    lockFall.rotation.z = -0.38 * k;
    rsa.position.x = bOff;
    if (!coax) {
      const sprRear = BF + 26 + bOff + 0.2, sprFront = SF - 4.5 - s;
      rSpring.position.x = sprRear; setLen(rSpring, sprFront - sprRear);
    } else {
      const sprRear = hoodEnd + 1, sprFront = SF - 3 - s;
      rSpring.position.x = sprRear; setLen(rSpring, Math.max(4, sprFront - sprRear));
    }
    if (P.trig === 'SA') { trigger.rotation.z = 0; trigger.position.x = TX - 3.5 * pull; }
    else trigger.rotation.z = -0.3 * pull;
    if (hammer) {
      striker.position.x = BF + pin;
      sSpring.position.x = SR + 3; setLen(sSpring, (BF - 12 + pin) - (SR + 3));
      hamPivot.rotation.z = ham;
      const base = new THREE.Vector2(SR + 2 - 42 * Math.sin(GRIP), -22 - 42 * Math.cos(GRIP));
      mainspring.position.set(base.x, base.y, 0); mainspring.rotation.z = Math.atan2(Math.cos(GRIP), Math.sin(GRIP));
      setLen(mainspring, 40 - 7 * clamp(ham / COCKED, 0, 1.2));
    } else {
      striker.position.x = BF + 1 + rel;
      sSpring.position.x = SR + 2; setLen(sSpring, (BF + 1 + rel - 20) - (SR + 2));
    }
    tbar.position.set(-6 * pull, disc ? -1.6 : 0, 0);
    plunger.position.y = -9.5 + (s < 0.5 ? 1.4 * pull : 0);
    slideStop.position.y = showLock ? 2.4 : 0;
    decock.rotation.z = c.mode === 'decock' ? 0.9 * Math.sin(Math.PI * seg(t, 0, 5)) : 0;
    thumb.rotation.z = c.safe ? 0.32 : 0;

    // magazine stack
    mag.visible = magIn || (c.magOut || 0) > 0;
    const bf = BF - s;
    const strip = feeding && n0 > 0 ? seg(bf, TOP_REAR_X - 1, BF) : 0;
    const rise = strip > 0 ? ease.out(seg(strip, 0.05, 0.4)) : 0;
    const colW = P.stack === 2 ? 2.6 : 0;
    for (let i = 0; i < CAP; i++) {
      const r = magRounds[i];
      if (i >= n0) { r.visible = false; continue; }
      r.visible = true;
      const col = (n0 - 1 - i) % 2 ? colW : -colW;
      if (i === 0 && strip > 0) {
        const rearX = Math.max(TOP_REAR_X, bf);
        const ry = lerp(TOP_Y, 0, ease.inOut(seg(strip, 0.45, 0.97)));
        const ny = lerp(TOP_Y, 0, ease.inOut(seg(strip, 0.05, 0.62)));
        r.position.set(rearX, ry, lerp(col, 0, seg(strip, 0, 0.5))); r.rotation.z = Math.atan2(ny - ry, OAL);
        continue;
      }
      rowPos(strip > 0 ? i - rise : i, tmp); r.position.set(tmp.x, tmp.y, col); r.rotation.z = 0;
    }
    rowPos(strip > 0 ? n0 - rise : n0, tmp);
    follower.position.set(tmp.x + OAL + 0.3, tmp.y + 0.3 - (rimR - 4.98), 0);
    const fy = tmp.y - 3, fxm = tmp.x + OAL / 2 - 0.85, by = YB + 7, bx = fxm - (fy - by) * TG;
    mSpring.position.set(bx, by, 0); setLen(mSpring, Math.max(5, (fy - by) / Math.cos(GRIP)));

    // chamber: live round or fired case, riding the extractor once the slide moves
    chamberRound.visible = !!item;
    if (item) {
      const caseOut = P.lock === 'blowback' ? 1 : seg(s, UNLOCK_B, 12), drop = (BF - PIVOT) * Math.sin(tilt);
      chamberRound.position.set(BF - s, drop * (1 - caseOut), 0);
      chamberRound.rotation.z = tilt * (1 - caseOut);
      chamberRound.userData.parts.bullet.visible = item === 'live' && !(fired && t >= 0);
    }
    flyBullet.visible = fired && t >= 0 && t < tE;
    if (flyBullet.visible) flyBullet.position.set(BF + C.seat + ball.bullet(t).x + bOff, 0, 0);
    mag.position.set(-magAxis.x * magOutU * 150, -magAxis.y * magOutU * 150, 0);
    applyExplode(ease.inOut(clamp(api.explode)));
    return { s, bOff, tilt, pull, rel, strip };
  }

  // ═══ Exploded view (field strip, then the internals pulled sideways) ═══
  const EXP = [
    [slide, [0, 72, 0]], [barrelPivot, [10, 40, 0]], [rsa, [0, 22, 0]], [rSpring, [0, coax ? 40 : 22, 0]],
    [striker, [-70, 0, 0]], [sSpring, [-70, 0, 0]], [plunger, [0, 14, 0]],
    [trigger, [0, -10, 46]], [tbar, [0, -10, 46]], [tSpring, [0, 0, 46]], [housing, [-10, 0, 46]], [lockBlock, [0, 0, -40]],
    [slideStop, [0, 0, -18]], [magCatch, [0, 0, -22]], [tdl, [0, 0, 0]], [chamberRound, [0, 40, 0]],
    [hamPivot, [-12, 6, 46]], [thumb, [0, 0, -22]],
  ];
  if (mainspring) EXP.push([mainspring, [-14, 0, 46]]);
  const lat = [...tdl.children.map(c => [c, 18])].map(([c, d]) => [c, c.position.z, d]);
  let lastU = 0;
  function undoExplode() {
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
  const labelAnchors = [
    ['slide', slide, [SR + 55, TOP + 1, 0]], ['barrel', barrel, [MUZ - 28, P.rOut, 0]], ['spring', coax ? rSpring : rsa, coax ? [10, P.rOut + 1.3, 0] : [SF - 48, RY + 4, 0]],
    ['striker', striker, [-20, 3, 0]], ['trigger', trigger, [0, -18, 4]], ['housing', housing, [SR + 8, -26, 7]],
    ['mag', mag, [TOP_REAR_X - 30, YB + 16, magW / 2]], ['frame', root, [xb(YB + 30) + 6, YB + 30, FH + 2]], ['extractor', slide, [BF - 10, 2, SH + 1]], ['sights', slide, [SF - 8, TOP + 6, 0]],
  ];
  if (P.lock === 'tilt') labelAnchors.push(['lockblock', lockBlock, [TX + 4, -21, -6]]);
  if (P.lock === 'block') labelAnchors.push(['lockblock', lockFall, [-12, -7, 0]]);
  if (hammer) labelAnchors.push(['hammer', hamPivot, [-8, 24, 3]]);
  if (P.safety) labelAnchors.push(['safety', P.safety === 'thumb' ? thumb : decock, [4, 3, 0]]);

  // ═══ World-space helpers ═══
  const muzzleWorld = (v = new THREE.Vector3()) => { v.set(MUZ, 0, 0); barrel.localToWorld(v); return v; };
  const boreDir = (v = new THREE.Vector3()) => { v.set(1, 0, 0).transformDirection(barrel.matrixWorld); return v; };
  const slideAxis = () => {
    const a = new THREE.Vector3(BF - 14, 10, 0), b = new THREE.Vector3(BF - 24, 10, 0);
    root.localToWorld(a); root.localToWorld(b); return [a, b];
  };

  // ═══ Texts (Hebrew) ═══════════════════════════════════════════════════════
  const cal = { p9: '9×19', acp45: '‎.45 ACP', acp380: '‎.380 ACP' }[P.cart];
  const ph = [];
  if (!hammer) {
    ph.push({ t0: -40, t1: -2.5, title: 'לחיצה על ההדק', text: 'מוט ההדק נע לאחור ומשלים את דריכת הנוקר, שהייתה חלקית. בדרך הוא דוחף מעלה את בוכנת נצרת הנוקר וכך פותח לנוקר את הדרך. לשונית הביטחון במרכז ההדק כבר שוחררה.' });
    ph.push({ t0: -2.5, t1: 0, title: 'שחרור הנוקר', text: 'המחבר מסיט את מוט ההדק מטה. הצלב משחרר את בליטת הנוקר, והקפיץ מאיץ את הנוקר קדימה. משך התנועה הזו, "זמן נעילה", הוא כ־2.5 מ״ש.' });
  } else {
    ph.push(P.trig === 'SA'
      ? { t0: -40, t1: -2.5, title: 'לחיצה על ההדק (SA)', text: 'ההדק נע בקו ישר לאחור ודוחף את מוט החיבור אל הצלב. הפטיש כבר דרוך, ולכן המשיכה קצרה וקלה. ירייה אפשרית רק כשנצרת האגודל למטה ונצרת כף היד לחוצה.' }
      : { t0: -40, t1: -2.5, title: 'לחיצה על ההדק (DA או SA)', text: 'אם הפטיש למטה, זו פעולה כפולה (DA): המשיכה הארוכה והכבדה גם דורכת את הפטיש לאחור וגם משחררת אותו. אם הפטיש כבר דרוך, למשל אחרי ירייה, זו פעולה יחידה (SA): משיכה קצרה וקלה.' });
    ph.push({ t0: -2.5, t1: 0, title: 'נפילת הפטיש', text: 'הצלב משחרר את הפטיש. הקפיץ הראשי שבידית מסובב אותו קדימה, והוא מכה בפין ההקשה הצף שבמחלק. הפין עף קדימה ופוגע בפיקה.' });
  }
  ph.push({ t0: 0, t1: tE, title: 'הצתה ותנועת הקליע', text: `הפיקה מציתה את אבק השריפה. תוך כ־${(ball.tPeak * 1000).toFixed(0)} מיקרו־שניות הלחץ מגיע לשיא של כ־${ball.peak.toFixed(0)} MPa (לפי המודל). התרמיל מתרחב ואוטם את בית הבליעה, והקליע מואץ לאורך החריקה.` });
  if (P.lock === 'blowback') {
    ph.push({ t0: tE, t1: tE + 0.75, title: 'הדף פשוט: אין נעילה', text: `הקליע יוצא ב־${ball.vMuzzle} מ׳/ש׳. אין שום נעילה: הלחץ דוחף את התרמיל אחורה ישר אל פני הבריח, והמחלק זז כבר בזמן שהקליע בקנה. רק המסה של המחלק והקפיץ סביב הקנה מאטים אותו, וזה מספיק בקליבר חלש כמו ${cal}.` });
  } else {
    ph.push({ t0: tE, t1: tE + 0.35, title: 'יציאה מהלוע ורתע נעול', text: `הקליע יוצא מהלוע ב־${ball.vMuzzle} מ׳/ש׳, עם אנרגיה של כ־${ball.energy.toFixed(0)} ג׳אול. עד עכשיו הקנה והמחלק נעו יחד, נעולים, כ־${(1.6 * K).toFixed(1)} מ״מ בלבד. כך הבריח נשאר סגור עד שהלחץ יורד לרמה בטוחה.` });
    ph.push(P.lock === 'tilt'
      ? { t0: tE + 0.35, t1: tE + 0.75, title: 'פתיחת הנעילה', text: id === 'm1911' ? 'אחרי כ־3 מ״מ תנועה משותפת, החוליה המתנדנדת שמתחת לקנה מסתובבת סביב הפין של עצר המחלק ומושכת את אחורי הקנה מטה. זיזי הנעילה שעל גב הקנה יוצאים מהחריצים שבתקרת המחלק, והקנה נעצר.' : 'אחרי כ־3 מ״מ תנועה משותפת, זיז הקנה פוגש את גוש הנעילה. אחורי הקנה נוטה מטה כ־3 מ״מ, תא הבליעה יוצא מחלון הפליטה, והקנה נעצר. המחלק ממשיך לבדו.' }
      : { t0: tE + 0.35, t1: tE + 0.75, title: 'נפילת גוש הנעילה', text: 'אחרי כמה מ״מ, בוכנה קטנה נעצרת בגוף ודוחפת את גוש הנעילה שמתחת לקנה. הגוש מסתובב מטה, זיזיו יוצאים מחריצי המחלק, והקנה נעצר. הקנה זז בקו ישר ולא נוטה, וזה טוב לדיוק.' });
  }
  ph.push({ t0: ph[ph.length - 1].t1, t1: tEject + 0.4, title: 'חילוץ ופליטה', text: 'החולץ אוחז בשפת התרמיל ומושך אותו לאחור. כשהתרמיל פוגע בפולט הקבוע שבצד שמאל, הוא מסתובב ונזרק ימינה, דרך חלון הפליטה.' });
  ph.push({ t0: tEject + 0.4, t1: tR0, title: 'מקסימום רתע', text: `הקפיץ המחזיר נדחס, המחלק מאבד מהירות ונעצר בסוף מהלכו, כ־${TRAVEL} מ״מ מאחור.${hammer ? ' בדרך המחלק דחף את הפטיש לאחור ודרך אותו מחדש.' : ''} מוט ההדק מנותק ולכן אי אפשר לירות שוב.` });
  ph.push({ t0: tR0, t1: tBattery - 2, title: 'חזרה והזנה', text: 'הקפיץ דוחף את המחלק קדימה. פני הבריח פוגשים את שולי הכדור העליון במחסנית ודוחפים אותו קדימה. חוד הקליע עולה על כבש ההזנה לתוך בית הבליעה, והמחסנית מעלה את הכדור הבא.' });
  ph.push({ t0: tBattery - 2, t1: tBattery + 0.5, title: hammer ? 'סגירה' : 'נעילה ודריכה חלקית', text: hammer ? `המחלק נסגר${P.lock === 'blowback' ? '' : ' והקנה ננעל שוב'}. הפטיש נשאר דרוך על הצלב, ולכן הירייה הבאה היא בפעולה יחידה (SA), עם משיכה קצרה וקלה.` : 'במילימטרים האחרונים הקנה עולה וננעל בחלון הפליטה. הצלב של מוט ההדק תופס את בליטת הנוקר, כך שהנוקר נשאר דרוך חלקית (כ־60%).' });
  ph.push({ t0: tBattery + 0.5, t1: 55, title: 'איפוס ההדק', text: 'כשהיורה משחרר את ההדק, מוט ההדק חוזר קדימה ומעל המחבר. נשמע "קליק" ההתאפסות, והאקדח מוכן לירייה הבאה.' });

  const parts = [
    ['slide', 'מחלק', 'lock', 'החלק העליון שנע בכל ירייה. נושא את פני הבריח, ' + (hammer ? 'פין ההקשה' : 'הנוקר') + ', החולץ והכוונות. גרור אותו לאחור כדי לדרוך, או רק כמה מילימטרים כדי לבדוק את בית הבליעה.'],
    ['barrel', 'קנה', 'lock', `${P.barrel.toFixed(0)} מ״מ. ` + (P.lock === 'tilt' ? 'בזמן הירייה הוא נעול במחלק, ואחרי כ־3 מ״מ של רתע הוא נוטה מטה ומשתחרר.' : P.lock === 'block' ? 'נעול במחלק בעזרת גוש נעילה שמתחתיו. הוא זז בקו ישר ולא נוטה.' : 'קבוע לגוף ולא זז בכלל. הקפיץ המחזיר מלופף סביבו.')],
    ...(P.lock !== 'blowback' ? [['lockblock', P.lock === 'tilt' ? (id === 'm1911' ? 'חוליה ופין עצר' : 'גוש נעילה') : 'גוש נעילה נופל', 'lock', P.lock === 'tilt' ? 'הקנה מחליק עליו ונוטה מטה, וכך נפתחת הנעילה.' : 'גוש שמתחת לקנה. הוא נועל את הקנה למחלק דרך שני זיזים, ונופל מטה כדי לשחרר אותו.']] : []),
    ['spring', coax ? 'קפיץ מחזיר סביב הקנה' : 'קפיץ מחזיר ומוט מוליך', 'spring', 'אוגר את אנרגיית הרתע ומחזיר את המחלק קדימה. הוא גם קובע כמה חזק המחלק נסגר ובאיזו מהירות הוא חוזר.'],
    ...(hammer ? [['hammer', 'פטיש וקפיץ ראשי', 'fire', P.trig === 'SA' ? 'הפטיש החיצוני. במצב דרוך הוא מוחזק על הצלב. לחיצה עליו דורכת אותו ביד.' : 'הפטיש החיצוני. בפעולה כפולה ההדק דורך ומשחרר אותו. אפשר גם לדרוך אותו ביד בלחיצה.'],
      ['striker', 'פין הקשה צף', 'fire', 'פין קצר שהפטיש מכה בו. הוא קצר מהתעלה שלו ולכן "צף", ולא נוגע בפיקה כשהפטיש במנוחה.']]
      : [['striker', 'נוקר וקפיץ נוקר', 'fire', 'במקום פטיש, נוקר ליניארי. במצב מנוחה הוא דרוך חלקית, ולחיצה על ההדק משלימה את הדריכה ומשחררת אותו.'],
        ['fpsafety', 'נצרת נוקר', 'fire', 'בוכנה שחוסמת את הנוקר. היא מתרוממת רק כשמוט ההדק נע לאחור, ולכן נפילה לא גורמת לירייה.']]),
    ['trigger', P.trig === 'striker' ? 'הדק ולשונית ביטחון' : 'הדק', 'fire', 'לחץ עליו כדי לירות.' + (P.trig === 'SA' ? ' בדגם הזה ההדק זז בקו ישר ולא מסתובב.' : '')],
    ['tbar', 'מוט הדק, צלב ומחבר', 'fire', 'מעביר את התנועה מההדק אל ' + (hammer ? 'הצלב שמחזיק את הפטיש' : 'הצלב שאוחז בנוקר') + '. המחבר מנתק אותו בזמן הרתע, ובכך מונע ירי אוטומטי.'],
    ['housing', hammer ? 'בית הצלב' : 'בית מנגנון ההדק', 'fire', 'מחזיק את הצלב, המחבר והפולט.'],
    ...(P.safety === 'thumb' ? [['safety', 'נצרת אגודל', 'fire', 'לחץ עליה כדי להעביר בין "נצור" ל"אש". כשהיא למעלה היא נועלת את הצלב ואת המחלק.']] : []),
    ...(P.safety === 'decocker' ? [['safety', 'מפרק פטיש / נצרה', 'fire', 'מנוף על המחלק. לחיצה עליו מורידה את הפטיש בבטחה, בלי ירייה: הוא מסובב את פין ההקשה הצידה ונועל אותו.']] : []),
    ['extractor', 'חולץ', 'feed', 'טופר בצד ימין של פני הבריח. נתפס בחריץ התרמיל ומושך אותו מבית הבליעה.'],
    ['ejector', 'פולט', 'feed', 'בליטה קבועה. התרמיל הנמשך לאחור פוגע בה ומסתובב החוצה, ימינה.'],
    ['mag', 'מחסנית', 'feed', `${CAP} כדורים ${P.stack === 2 ? 'בשתי שורות מדורגות' : 'בשורה אחת'}. הקפיץ והמוליך הכתום דוחפים את הערימה כלפי מעלה, אל שפתי ההזנה.`],
    ['magcatch', 'תפס מחסנית', 'feed', 'לחץ עליו כדי לשחרר את המחסנית.'],
    ['slidestop', 'עצר מחלק', 'lock', 'כשהמחסנית מתרוקנת, המוליך מרים את העצר והמחלק נשאר פתוח. כשהמחלק פתוח, לחץ על העצר כדי לשחרר את המחלק ולהזין כדור.'],
    ['ammo', `תחמושת ${cal}`, 'ammo', `תרמיל באורך ${C.caseLen} מ״מ, אורך כולל ${OAL} מ״מ, קליע של ${(P.mass * 1000).toFixed(1)} ג׳.`],
    ['frame', 'גוף', 'body', P.frame === 'polymer' ? `גוף פולימר עם ידית מחוספסת בזווית של ${P.grip}° ושמורת הדק${P.rail ? ' ומסילת אביזרים' : ''}.` : `גוף מתכת עם ידית בזווית של ${P.grip}°.`],
    ...(P.grips ? [['grips', 'לוחיות אחיזה', 'body', P.grips === 'wood' ? 'לוחיות עץ אגוז עם חריטת יהלומים.' : 'לוחיות פלסטיק שחור מחוספס.']] : []),
    ['sights', 'כוונות', 'body', 'להב קדמי עם נקודה וחריץ אחורי.'],
  ].map(([key, name, sys, desc]) => ({ key, name, sys, desc }));

  const trigName = { striker: 'נוקר (דרוך חלקית)', SA: 'פטיש, פעולה יחידה (SA)', DASA: 'פטיש, פעולה כפולה/יחידה (DA/SA)' }[P.trig];
  const lockName = { tilt: 'רתע קצר, קנה נוטה', block: 'רתע קצר, גוש נעילה נופל', blowback: 'הדף פשוט, קנה קבוע' }[P.lock];
  const specs = [
    ['קליבר', cal], ['מנגנון', lockName], ['הצתה', trigName], ['קיבולת', `${CAP}+1`], ['אורך קנה', `${P.barrel.toFixed(0)} מ״מ`], ...P.specsExtra,
    ['מהלך מחלק', `${TRAVEL} מ״מ`], ['מהירות לוע', `${ball.vMuzzle} מ׳/ש׳`], ['לחץ שיא (מודל)', `${ball.peak.toFixed(0)} MPa`],
    ['זמן בקנה', `${(ball.tExit * 1000).toFixed(0)} µs`], ['אנרגיית לוע', `${ball.energy.toFixed(0)} J`],
  ];

  const events = (c) => {
    if (c.mode === 'fire') {
      const ev = [{ t: -2.5, type: 'sear' }, { t: 0, type: 'shot' }, { t: tE, type: 'muzzle' }, { t: tEject, type: 'eject' }, { t: 42, type: 'reset' }];
      ev.push(c.lockBack ? { t: tStop, type: 'lockback' } : { t: tBattery, type: 'battery' });
      return ev;
    }
    if (c.mode === 'release') return [{ t: RELEASE_D, type: 'battery' }];
    if (c.mode === 'dry') return [{ t: -2.5, type: c.strikerFall ? 'dryclick' : 'deadtrigger' }];
    if (c.mode === 'decock') return [{ t: 3.2, type: 'decock' }];
    if (c.mode === 'cock') return [{ t: 5, type: 'cocked' }];
    return [];
  };
  const timeline = (c) => c.mode === 'release' ? { start: -2, end: RELEASE_D + 4 } : c.mode === 'dry' ? { start: -40, end: 45 } : (c.mode === 'decock' || c.mode === 'cock') ? { start: 0, end: 7 } : { start: -40, end: 55 };

  const actionFor = (part) => ({ slide: 'rack', sights: 'rack', extractor: 'rack', trigger: 'trigger', slidestop: 'slidestop', magcatch: 'magcatch', hammer: 'hammer', safety: P.safety === 'thumb' ? 'safety' : P.safety === 'decocker' ? 'decock' : null })[part] || null;
  const hints = { rack: 'גרור לאחור: דריכה / בדיקת בית בליעה', trigger: 'לחיצה: ירי', slidestop: 'לחיצה: שחרור המחלק', magcatch: 'לחיצה: שחרור המחסנית', hammer: 'לחיצה: דריכת הפטיש ביד', safety: 'לחיצה: נצרה / אש', decock: 'לחיצה: הורדת הפטיש בבטחה' };

  const cx = (SR + SF) / 2, cy = (YB + TOP) / 2;
  const api = {
    explode: 0, labelAnchors, kind: 'pistol', spec: P, firing: P.firing, trig: P.trig, lock: P.lock, safety: P.safety,
    id, name: P.name, chip: P.chip, hud: P.hud, title: P.title,
    desc: P.desc + ' אפשר לסובב אותו באצבע, לגרור את המחלק כדי לדרוך וללחוץ על ההדק כדי לירות.',
    root, nodes: { slide, barrel, trigger, mag, slideStop, magCatch, lockBlock }, ball, capacity: CAP, specs, parts, phases: ph, events, timeline, pose, setMagOut, manual, actionFor, hints, slideAxis,
    muzzleWorld, boreDir, ejectCase: chamberRound, travel: TRAVEL, stopPos: STOP,
    slideS: (t) => sFire(t, false), slideMax: TRAVEL, cycleEnd: tBattery,
    ejectVel: () => new THREE.Vector3(-1.2 + Math.random() * 0.6, 2.6 + Math.random() * 0.8, 4.2 + Math.random() * 1.2),
    camera: (() => { const tg = new THREE.Vector3(cx - 10.5, cy + 10.4, 0), k = Math.max(0.78, (SF - SR) / 186); return { target: tg, pos: tg.clone().add(new THREE.Vector3(85 * k, 90 * k, 320 * k)) }; })(),
    grip: new THREE.Vector3(TX - 68, -60, 0), targetDist: 7000, flip: P.flip, cyclicAuto: false, interactive: true,
    floor: YB - 14, cart: C, cal: boreR * 2,
    finishMats: { slide: slideMat, frame: frameMat, polymer: P.frame === 'polymer' },
    labels: { s: 'מחלק' },
  };
  return api;
}
