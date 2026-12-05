import * as THREE from 'three';
import { profile, rod, tube, lathe, springGeom, setLen, cartridge, CART, ease, seg, clamp, lerp } from '../geom.js';
import { solveBallistics } from '../ballistics.js';

// ─────────────────────────────────────────────────────────────────────────────
// Striker-fired 9×19 pistol, Glock-17 class dimensions (mm).
// Operating system: short recoil, Browning-type tilting barrel ("locked breech").
// Axes: +X toward the muzzle, +Y up, +Z = the pistol's right side (ejection side).
// Bore axis at y = 0. Breech face in battery at x = -26.
// ─────────────────────────────────────────────────────────────────────────────

const BF = -26;              // breech face in battery
const MUZ = 88.6;            // muzzle
const TRAVEL = 38;           // full slide travel
const STOP = 36.5;           // slide-stop catch position
const UNLOCK_A = 3, UNLOCK_B = 5.5;   // slide travel where the barrel starts / finishes tilting
const TILT = 0.028;          // rad, ≈ 3 mm drop at the chamber
const PIVOT = 85;            // barrel pivots near the muzzle bushing
const GRIP = 22 * Math.PI / 180;
const DY = 5.3;              // vertical pitch between rounds in the double-stack magazine
const TOP_REAR_X = -60, TOP_Y = -12.5;
const CAP = 17;

export function createPistol(M, xr) {
  const ball = solveBallistics({ mass: 0.008, bore: 9.01, travel: 98, vMuzzle: 375, tp: 0.00011, a: 1.6 });
  const tE = ball.tExit;

  const root = new THREE.Group(); root.name = 'pistol';
  const R = (geo, mat, part, opt = {}) => { const m = new THREE.Mesh(geo, mat); m.castShadow = m.receiveShadow = true; m.userData.part = part; xr.add(m, opt); return m; };

  // ── Frame (polymer) ───────────────────────────────────────────────────────
  const framePts = [[74, -22.2], [74, -26], [70, -29], [14, -29], [12, -33], [11, -46], [7, -52], [0, -54], [-36, -54],
    [-44, -70], [-52, -88], [-60, -104], [-66, -118], [-68, -124], [-72, -127], [-122, -127], [-125, -124],
    [-121, -110], [-108, -80], [-96, -50], [-90, -34], [-92, -26], [-98, -20], [-101, -16], [-99, -12], [40, -12], [44, -22.2]];
  const guardHole = [[6, -31], [5, -44], [1, -49], [-27, -49], [-30, -45], [-31, -31]];
  const frame = R(profile(framePts, 28, { bevel: 2.4, holes: [guardHole] }), M.polymer, 'frame', { xr: 'shell', sys: 'body', cut: true });
  root.add(frame);
  // grip texture panels (slightly proud, darker)
  const tex = R(profile([[-50, -64], [-64, -100], [-112, -100], [-100, -64]], 28.5, { bevel: 0.5 }), M.polymer2, 'frame', { xr: 'shell', sys: 'body', cut: true });
  root.add(tex);
  // takedown lever
  const tdl = R(new THREE.BoxGeometry(4, 5, 30), M.steel, 'frame', { sys: 'lock' }); tdl.position.set(-8, -14.5, 0); root.add(tdl);

  // locking block (steel insert the barrel lug cams against)
  const lockBlock = R(new THREE.BoxGeometry(12, 8, 12), M.steel, 'lockblock', { sys: 'lock' });
  lockBlock.position.set(-8, -17.5, 0); root.add(lockBlock);

  // trigger housing + ejector (rear steel insert)
  const housing = R(new THREE.BoxGeometry(24, 13, 14), M.steel, 'housing', { sys: 'fire' }); housing.position.set(-62, -19.5, 0); root.add(housing);
  const ejector = R(new THREE.BoxGeometry(3, 9, 2.2), M.steel, 'ejector', { sys: 'feed' }); ejector.position.set(-51, -8.5, -3.2); root.add(ejector);
  const connector = R(new THREE.BoxGeometry(7, 6, 1), M.steel, 'tbar', { sys: 'fire' }); connector.position.set(-58, -16, -4.8); connector.rotation.z = 0.5; root.add(connector);

  // slide stop lever (left side)
  const slideStop = new THREE.Group(); slideStop.position.set(-18, -13.5, -14.4); root.add(slideStop);
  slideStop.add(R(new THREE.BoxGeometry(16, 3, 1.6), M.steel, 'slidestop', { sys: 'lock' }));

  // ── Trigger (pivots on the trigger pin) ──────────────────────────────────
  const trigger = new THREE.Group(); trigger.position.set(-12, -26, 0); root.add(trigger);
  const blade = R(profile([[-2.5, 3], [2.5, 3], [3.2, -8], [1.5, -18], [-2.6, -21], [-4, -19], [-2, -8]], 6.5, { bevel: 0.8 }), M.polymer, 'trigger', { sys: 'fire' });
  trigger.add(blade);
  const tsafety = R(profile([[-1, -2], [1.5, -2], [2.4, -10], [0.6, -17], [-1, -15]], 2.2, { bevel: 0.3 }), M.dark, 'trigger', { sys: 'fire' });
  tsafety.position.set(0.6, 0, 0); trigger.add(tsafety);
  const tSpring = R(springGeom(8, 1.2, 0.25, 10), M.spring, 'trigger', { sys: 'spring' });
  tSpring.position.set(-48, -14.5, 3); root.add(tSpring);

  // trigger bar + cruciform (the bar's rear end holds the striker lug)
  const tbar = new THREE.Group(); root.add(tbar);
  const bar = R(new THREE.BoxGeometry(48, 2, 1.2), M.steel, 'tbar', { sys: 'fire' }); bar.position.set(-35, -15, -3.4); tbar.add(bar);
  const cruc = R(new THREE.BoxGeometry(4, 3, 7), M.steel, 'tbar', { sys: 'fire' }); cruc.position.set(-57.5, -13.7, -0.3); tbar.add(cruc);

  // ── Barrel (tilting) ──────────────────────────────────────────────────────
  const barrelPivot = new THREE.Group(); root.add(barrelPivot);
  const barrel = new THREE.Group(); barrel.position.x = -PIVOT; barrelPivot.add(barrel);
  const bTube = R(tube(MUZ - BF, 6.7, 4.5), M.barrel, 'barrel', { xr: 'glass', sys: 'lock', cut: true }); bTube.position.x = BF; barrel.add(bTube);
  const hood = R(profile([[BF, -7], [12, -7], [12, 7], [6, 14.3], [BF, 14.3]], 14.4, { bevel: 0.8 }), M.barrel, 'barrel', { xr: 'glass', sys: 'lock', cut: true });
  barrel.add(hood);
  const lug = R(profile([[-20, -13.5], [-4, -13.5], [-2, -7], [-22, -7]], 8, { bevel: 0.5 }), M.barrel, 'barrel', { xr: 'glass', sys: 'lock', cut: true });
  barrel.add(lug);

  // ── Recoil spring assembly (guide rod rides on the barrel lug) ─────────────
  const rsa = new THREE.Group(); root.add(rsa);
  const rodM = R(rod(86, 1.9, 14), M.steel, 'spring', { sys: 'spring' }); rodM.position.set(-3, -16.5, 0); rsa.add(rodM);
  const rodBase = R(rod(5, 4, 18), M.polymer, 'spring', { sys: 'spring' }); rodBase.position.set(-5, -16.5, 0); rsa.add(rodBase);
  const rSpring = R(springGeom(14, 4.6, 0.55), M.spring, 'spring', { sys: 'spring' }); rSpring.position.set(0, -16.5, 0); root.add(rSpring);

  // ── Slide (hollow-port construction: full left half + right half with the port cut) ──
  const slide = new THREE.Group(); root.add(slide);
  const slideFull = [[-97.5, -12], [44, -12], [44, -22], [86, -22], [88.5, -19], [88.5, 9], [83, 15], [-94.5, 15], [-97.5, 12]];
  const slidePort = [[-97.5, -12], [44, -12], [44, -22], [86, -22], [88.5, -19], [88.5, 9], [83, 14.9], [12, 14.9], [12, -2], [-27, -2], [-27, 14.9], [-94.5, 14.9], [-97.5, 12]];
  const sL = R(profile(slideFull, 14.75, { bevel: 0.6 }), M.slide, 'slide', { xr: 'shell', sys: 'lock', cut: true }); sL.position.z = -5.375; slide.add(sL);
  const sR = R(profile(slidePort, 10.75, { bevel: 1.1 }), M.slide, 'slide', { xr: 'shell', sys: 'lock', cut: true }); sR.position.z = 7.375; slide.add(sR);
  for (let i = 0; i < 7; i++) for (const z of [-12.9, 12.9]) {   // rear serrations
    const g = R(new THREE.BoxGeometry(1.4, 20, 0.6), M.dark, 'slide', { xr: 'shell', sys: 'lock' }); g.position.set(-91 + i * 3.2, 1, z); slide.add(g);
  }
  const fSight = R(new THREE.BoxGeometry(3.5, 6, 3.4), M.dark, 'sights', { sys: 'body' }); fSight.position.set(80, 17.5, 0); slide.add(fSight);
  const dot = R(new THREE.CylinderGeometry(0.9, 0.9, 0.6, 12), M.white, 'sights', { sys: 'body' }); dot.rotation.z = Math.PI / 2; dot.position.set(78.1, 19, 0); slide.add(dot);
  for (const z of [-4.2, 4.2]) { const r = R(new THREE.BoxGeometry(5, 6.5, 4.6), M.dark, 'sights', { sys: 'body' }); r.position.set(-88, 17.8, z); slide.add(r); }

  // striker assembly (moves inside the slide)
  const striker = new THREE.Group(); slide.add(striker);
  striker.add(R(lathe([[-55, 0], [-55, 2.2], [-22, 2.2], [-21, 3.4], [-18, 3.4], [-17, 2.6], [-4, 2.6], [-3, 1.25], [0, 1.0], [0, 0]]), M.steel, 'striker', { sys: 'fire' }));
  const sLug = R(new THREE.BoxGeometry(3.5, 10.5, 2.6), M.steel, 'striker', { sys: 'fire' }); sLug.position.set(-30, -7.3, 0); striker.add(sLug);
  const sSpring = R(springGeom(16, 2.2, 0.35), M.spring, 'striker', { sys: 'spring' }); sSpring.position.set(-94, 0, 0); slide.add(sSpring);
  const plunger = R(rod(6, 1.6, 12), M.steel, 'fpsafety', { sys: 'fire' }); plunger.rotation.z = Math.PI / 2; plunger.position.set(-40, -9.5, 0); slide.add(plunger);
  const extractor = R(profile([[-42, -1.5], [-26.6, -1.5], [-25.6, 0.8], [-26.8, 3.5], [-42, 3.5]], 2.4, { bevel: 0.3 }), M.steel, 'extractor', { sys: 'feed' });
  extractor.position.z = 6.2; slide.add(extractor);

  // ── Magazine ──────────────────────────────────────────────────────────────
  const mag = new THREE.Group(); root.add(mag);
  const magAxis = new THREE.Vector2(Math.sin(GRIP), Math.cos(GRIP));   // bottom → top
  const magBody = R(profile([[-27.5, -8], [-64, -8], [-109.2, -121], [-72.7, -121]], 22, { bevel: 1, holes: [[[-30, -10], [-61.5, -10], [-105.8, -119], [-74.5, -119]]] }), M.polymer, 'mag', { xr: 'glass', sys: 'feed', cut: true });
  mag.add(magBody);
  const floor = R(profile([[-71, -121], [-111, -121], [-112, -126], [-70, -126]], 25, { bevel: 1 }), M.polymer, 'mag', { xr: 'glass', sys: 'feed', cut: true });
  mag.add(floor);
  const follower = R(profile([[0, 0], [-31, 0], [-32, -4], [-1, -4]], 19, { bevel: 0.6 }), M.orange, 'mag', { sys: 'feed' });
  mag.add(follower);
  const mSpring = R(springGeom(9, 7.5, 0.5), M.spring, 'mag', { sys: 'spring' });
  mSpring.rotation.z = Math.PI / 2 - GRIP; mSpring.scale.set(1, 1.7, 1.2); mag.add(mSpring);

  // ── Ammunition: 17 in the magazine + 1 in the chamber ────────────────────
  const mkRound = () => {
    const c = cartridge(CART.p9, M);
    c.traverse(o => { if (o.isMesh) { o.castShadow = true; o.userData.part = 'ammo'; xr.add(o, { sys: 'ammo' }); } });
    return c;
  };
  const magRounds = []; for (let i = 0; i < CAP; i++) { const r = mkRound(); mag.add(r); magRounds.push(r); }
  const chamberRound = mkRound(); root.add(chamberRound);
  const flyBullet = R(lathe(CART.p9.bulletPts), M.copper, 'ammo', { sys: 'ammo' }); root.add(flyBullet); flyBullet.visible = false;

  const rowPos = (L, out = { x: 0, y: 0 }) => { out.x = TOP_REAR_X - L * DY * Math.tan(GRIP); out.y = TOP_Y - L * DY; return out; };

  // ── Kinematics ────────────────────────────────────────────────────────────
  const tC0 = tE + 1.0, tCd = 7.6, tD0 = tC0 + tCd, tR0 = tD0 + 0.8, tRd = 10;
  const tBattery = tR0 + tRd;

  // slide travel s(t) [mm] for a firing cycle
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
  const slideS = (t, c) => {
    if (c.mode === 'fire') return sFire(t, c.lockBack);
    if (c.mode === 'release') return t <= 0 ? STOP : STOP * (1 - Math.pow(clamp(t / RELEASE_D), 1.5));
    return c.locked ? STOP : 0;
  };
  const findT = (f, target, a, b, rising) => { for (let t = a; t <= b; t += 0.005) if (rising ? f(t) >= target : f(t) <= target) return t; return b; };
  const tEject = findT(t => sFire(t, false), 26, 0, tD0, true);
  const tStop = findT(t => sFire(t, true), STOP + 0.01, tR0, tBattery, false);

  const trigPull = (t, c) => {
    if (c.mode !== 'fire' && c.mode !== 'dry') return 0;
    if (t < -40) return 0;
    if (t < -2.5) return ease.inOut(seg(t, -40, -2.5));
    if (t < 30) return 1;
    return 1 - ease.out(seg(t, 30, 42));
  };

  const tmp = { x: 0, y: 0 };
  function pose(t, c) {
    const s = slideS(t, c);
    const fired = c.mode === 'fire';
    // barrel: locked to the slide for the first 3 mm, then cams down on the locking block and stops
    const k = ease.inOut(seg(s, UNLOCK_A, UNLOCK_B));
    const bOff = -(Math.min(s, UNLOCK_A) + 1.5 * k);
    const tilt = TILT * k;
    slide.position.x = -s;
    barrelPivot.position.set(PIVOT + bOff, 0, 0); barrelPivot.rotation.z = tilt;
    rsa.position.x = bOff;
    const sprRear = -0 + bOff + 2, sprFront = 84 - s;
    rSpring.position.x = sprRear; setLen(rSpring, sprFront - sprRear);

    // trigger, trigger bar, striker
    const pull = trigPull(t, c);
    trigger.rotation.z = -0.3 * pull;
    let rel;
    if (c.mode === 'fire') {
      if (t < -2.5) rel = -4.5 - 2 * pull;
      else if (t < 0) rel = -6.5 + 6.5 * ease.in(seg(t, -2.5, 0));
      else if (t < tR0) rel = 0;
      else rel = Math.min(0, -4.5 + s);
    } else if (c.mode === 'release') rel = Math.min(0, -4.5 + s);
    else rel = c.locked || c.uncocked ? 0 : -4.5;
    striker.position.x = BF + 1 + rel;
    sSpring.position.x = -94; setLen(sSpring, (BF + 1 + rel - 20) - (-94));
    const disc = (c.mode === 'fire' && t > -2.5 && t < 40) || (c.mode === 'dry');
    tbar.position.set(-6 * pull, disc ? -1.6 : 0, 0);
    plunger.position.y = -9.5 + (s < 0.5 ? 1.4 * pull : 0);

    // slide stop
    const locked = (c.mode === 'fire' && c.lockBack && t >= tStop - 4) || ((c.mode === 'rest' || c.mode === 'dry') && c.locked);
    slideStop.position.y = -13.5 + (locked ? 2.2 : 0);

    // magazine stack
    const n0 = c.mag;
    let strip = 0;   // progress of the top round leaving the magazine
    const feeding = (c.mode === 'fire' && c.feeds && t > tR0) || c.mode === 'release';
    const bf = BF - s;
    if (feeding) strip = seg(bf, -61, BF);
    const remain = feeding && strip > 0 ? n0 - 1 : n0;
    const rise = feeding && strip > 0 ? ease.out(seg(strip, 0.05, 0.4)) : 0;
    for (let i = 0; i < CAP; i++) {
      const r = magRounds[i];
      // index i = 0 is the top round of the *initial* stack
      if (i >= n0) { r.visible = false; continue; }
      r.visible = true;
      const col = (n0 - 1 - i) % 2 ? 2.6 : -2.6;
      if (i === 0 && feeding && strip > 0) {
        // stripped round: rear rides on the breech face, nose climbs the feed ramp
        const rearX = Math.max(TOP_REAR_X, bf);
        const ry = lerp(TOP_Y, 0, ease.inOut(seg(strip, 0.45, 0.97)));
        const ny = lerp(TOP_Y, 0, ease.inOut(seg(strip, 0.05, 0.62)));
        const ang = Math.atan2(ny - ry, CART.p9.len);
        r.position.set(rearX, ry, lerp(col, 0, seg(strip, 0, 0.5))); r.rotation.z = ang;
        continue;
      }
      const L = feeding && strip > 0 ? i - rise : i;
      rowPos(L, tmp); r.position.set(tmp.x, tmp.y, col); r.rotation.z = 0;
    }
    // follower + spring
    const Lf = feeding && strip > 0 ? remain : n0;
    const LfA = feeding && strip > 0 ? (n0 - rise) : n0;
    rowPos(LfA, tmp);
    follower.position.set(tmp.x + 30, tmp.y + 0.3, 0);
    const fy = tmp.y - 3, fx = tmp.x + 14;
    const by = -119, bx = fx - (fy - by) * Math.tan(GRIP);
    mSpring.position.set(bx, by, 0); setLen(mSpring, (fy - by) / Math.cos(GRIP));
    void Lf;

    // chambered cartridge → spent case → ejected
    let showCase = c.chambered;
    if (fired) showCase = t < tEject;
    if (c.mode === 'release') showCase = false;
    chamberRound.visible = showCase;
    if (showCase) {
      const caseOut = seg(s, UNLOCK_B, 12);
      const drop = (BF - PIVOT) * Math.sin(tilt);
      chamberRound.position.set(BF - s, drop * (1 - caseOut), 0);
      chamberRound.rotation.z = tilt * (1 - caseOut);
      chamberRound.userData.parts.bullet.visible = !(fired && t >= 0);
    }
    // bullet in the bore
    flyBullet.visible = fired && t >= 0 && t < tE;
    if (flyBullet.visible) flyBullet.position.set(BF + CART.p9.seat + ball.bullet(t).x + bOff, 0, 0);

    return { s, bOff, tilt, pull, rel, strip };
  }

  // world-space helpers for FX
  const muzzleWorld = (v = new THREE.Vector3()) => { v.set(MUZ, 0, 0); barrel.localToWorld(v); return v; };
  const boreDir = (v = new THREE.Vector3()) => { v.set(1, 0, 0).transformDirection(barrel.matrixWorld); return v; };
  const portWorld = (v = new THREE.Vector3()) => { v.set(-10, 6, 10); slide.localToWorld(v); return v; };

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
    ['slide', 'מחלק', 'lock', 'החלק העליון שנע בכל ירייה. נושא את פני הבריח, הנוקר, החולץ והכוונות. מסתו וכוח הקפיץ המחזיר קובעים את קצב המחזור.'],
    ['barrel', 'קנה', 'lock', '114 מ״מ עם חריקה פוליגונלית. בזמן הירייה הוא נעול במחלק, דרך ה"גג" שלו שנכנס לחלון הפליטה. אחרי 3 מ״מ של רתע הוא נוטה מטה ומשתחרר.'],
    ['lockblock', 'גוש נעילה', 'lock', 'שתל פלדה בגוף. זיז הקנה מחליק עליו והוא מטה את הקנה, וכך פותח את הנעילה.'],
    ['spring', 'קפיץ מחזיר ומוט מוליך', 'spring', 'אוגר את אנרגיית הרתע ומחזיר את המחלק קדימה. הוא גם קובע כמה חזק המחלק ננעל ובאיזו מהירות הוא חוזר.'],
    ['striker', 'נוקר וקפיץ נוקר', 'fire', 'במקום פטיש, נוקר ליניארי. במצב מנוחה הוא דרוך חלקית, ולחיצה על ההדק משלימה את הדריכה ומשחררת אותו.'],
    ['fpsafety', 'נצרת נוקר', 'fire', 'בוכנה שחוסמת את הנוקר. היא מתרוממת רק כשמוט ההדק נע לאחור, ולכן נפילה לא גורמת לירייה.'],
    ['trigger', 'הדק ולשונית ביטחון', 'fire', 'הלשונית שבמרכז ההדק חוסמת אותו מלזוז לאחור, אלא אם האצבע לוחצת עליה ישירות.'],
    ['tbar', 'מוט הדק, צלב ומחבר', 'fire', 'מוט ההדק מעביר את התנועה מההדק לצלב שאוחז בנוקר. המחבר מטה אותו מטה ברגע השבירה, ושוב בזמן הרתע, ובכך מונע ירי אוטומטי.'],
    ['housing', 'בית מנגנון ההדק', 'fire', 'שתל פלדה שמחזיק את המחבר ואת הפולט.'],
    ['extractor', 'חולץ', 'feed', 'טופר בצד ימין של פני הבריח. נתפס בחריץ התרמיל ומושך אותו מבית הבליעה.'],
    ['ejector', 'פולט', 'feed', 'בליטה קבועה. התרמיל הנמשך לאחור פוגע בה ומסתובב החוצה, ימינה.'],
    ['mag', 'מחסנית', 'feed', '17 כדורים בשתי שורות מדורגות. הקפיץ והמוליך הכתום דוחפים את הערימה כלפי מעלה, אל שפתי ההזנה.'],
    ['slidestop', 'עצר מחלק', 'lock', 'כשהמחסנית מתרוקנת, המוליך מרים את העצר והמחלק נשאר פתוח. זה סימן ברור שצריך להחליף מחסנית.'],
    ['ammo', 'תחמושת 9×19', 'ammo', 'קליע של 8 גרם (124 גריין) בתרמיל באורך 19.15 מ״מ. הפיקה בבסיס מציתה את המטען.'],
    ['frame', 'גוף', 'body', 'גוף פולימר עם ידית אחיזה בזווית של 22°, שמורת הדק ומסילת אביזרים.'],
    ['sights', 'כוונות', 'body', 'להב קדמי עם נקודה וחריץ אחורי. קו הכוונות כ־165 מ״מ.'],
  ].map(([key, name, sys, desc]) => ({ key, name, sys, desc }));

  const specs = [
    ['קליבר', '9×19 מ״מ'], ['מנגנון', 'רתע קצר, קנה נוטה'], ['קיבולת', '17+1'], ['אורך קנה', '114 מ״מ'],
    ['מהלך מחלק', `${TRAVEL} מ״מ`], ['מהירות לוע', `${ball.vMuzzle} מ׳/ש׳`], ['לחץ שיא (מודל)', `${ball.peak.toFixed(0)} MPa`],
    ['זמן בקנה', `${(ball.tExit * 1000).toFixed(0)} µs`], ['זמן מחזור', `≈${tBattery.toFixed(0)} מ״ש`], ['אנרגיית לוע', `${ball.energy.toFixed(0)} J`],
  ];

  // events fired as the simulation clock crosses them
  const events = (c) => {
    if (c.mode === 'fire') {
      const ev = [{ t: -2.5, type: 'sear' }, { t: 0, type: 'shot' }, { t: tE, type: 'muzzle' }, { t: tEject, type: 'eject' }, { t: 42, type: 'reset' }];
      ev.push(c.lockBack ? { t: tStop, type: 'lockback' } : { t: tBattery, type: 'battery' });
      return ev;
    }
    if (c.mode === 'release') return [{ t: RELEASE_D, type: 'battery' }];
    if (c.mode === 'dry') return [{ t: -2.5, type: 'dryclick' }];
    return [];
  };
  const timeline = (c) => c.mode === 'release' ? { start: -2, end: RELEASE_D + 4 } : c.mode === 'dry' ? { start: -40, end: 45 } : { start: -40, end: 55 };

  const setMagOut = (u) => { mag.position.set(-magAxis.x * u * 150, -magAxis.y * u * 150, 0); };

  return {
    id: 'pistol', name: 'אקדח 9 מ״מ', hud: 'STRIKER 9×19 · SHORT RECOIL', title: 'אקדח חצי־אוטומטי, מנגנון נוקר',
    desc: 'אקדח פולימר במידות גלוק 17. פועל ברתע קצר עם קנה נוטה ("נעילת בראונינג"), ויורה באמצעות נוקר דרוך חלקית. כל חלק מודל בנפרד ומונע לפי מודל בליסטי פנימי.',
    root, ball, capacity: CAP, specs, parts, phases, events, timeline, pose, setMagOut,
    muzzleWorld, boreDir, portWorld, ejectCase: chamberRound,
    slideS: (t) => sFire(t, false), slideMax: TRAVEL, cycleEnd: tBattery,
    ejectVel: () => new THREE.Vector3(-1.2 + Math.random() * 0.6, 2.6 + Math.random() * 0.8, 4.2 + Math.random() * 1.2),
    camera: { target: new THREE.Vector3(-15, -40, 0), pos: new THREE.Vector3(40, 40, 330) },
    grip: new THREE.Vector3(-80, -60, 0), targetDist: 7000, flip: 0.16, cyclicAuto: false,
    labels: { s: 'מחלק' },
  };
}
