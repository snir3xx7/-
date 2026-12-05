import * as THREE from '../../vendor/three.module.min.js';
import { profile, rod, tube, lathe, springGeom, setLen, cartridge, CART, ease, seg, clamp, lerp } from '../geom.js';
import { solveBallistics } from '../ballistics.js';

// ─────────────────────────────────────────────────────────────────────────────
// 5.56×45 carbine (M4 class, 14.5" barrel). Direct gas impingement with a
// rotating 7-lug bolt; hammer-fired fire-control group with semi/auto.
// Axes as the pistol: +X muzzle, +Y up, +Z right side. Bolt face in battery x = 0.
// ─────────────────────────────────────────────────────────────────────────────

const MUZ = 368, HIDER = 412;
const GAS_X = 190;                       // gas block / port position from the bolt face
const FREE = 3.6, UNLK = 7.6;            // carrier free travel; carrier travel at which the bolt is fully unlocked
const CTRAVEL = 82;                      // carrier travel (carbine buffer system)
const CATCH = 77.6;                      // carrier held by the bolt catch on an empty magazine
const CAR_REAR = -175, BUF_LEN = 82, TUBE_END = -390;
const DY = 4.9, TOP_REAR_X = -66, TOP_Y = -11, CAP = 30;
const HPIV = new THREE.Vector2(-114, -26);      // hammer pivot
const H_FIRED = 0.72, H_COCKED = -1.25;          // hammer angles (rad, + forward)

export function createRifle(M, xr) {
  const ball = solveBallistics({ mass: 0.004, bore: 5.70, travel: 325, vMuzzle: 880, tp: 0.00016, a: 1.4, gasPortAt: GAS_X - CART.r556.seat });
  const tE = ball.tExit, tPort = ball.tPort;

  const root = new THREE.Group(); root.name = 'rifle';
  const R = (geo, mat, part, opt = {}) => { const m = new THREE.Mesh(geo, mat); m.castShadow = m.receiveShadow = true; m.userData.part = part; xr.add(m, opt); return m; };

  // ── Upper receiver, rail, handguard, barrel ───────────────────────────────
  const upperPts = [[-195, -10], [62, -10], [62, 20], [-195, 20]];
  // right half carries the ejection port
  const uL = R(profile(upperPts, 13.5, { bevel: 1.2 }), M.alum, 'upper', { xr: 'shell', sys: 'body', cut: true }); uL.position.z = -6.75; root.add(uL);
  const uR = R(profile([[-195, -10], [-72, -10], [-72, 7], [4, 7], [4, -10], [62, -10], [62, 20], [-195, 20]], 13.5, { bevel: 1.2 }), M.alum, 'upper', { xr: 'shell', sys: 'body', cut: true });
  uR.position.z = 6.75; root.add(uR);
  const rail = R(new THREE.BoxGeometry(250, 7, 21), M.alum, 'upper', { xr: 'shell', sys: 'body', cut: true }); rail.position.set(-68, 23.5, 0); root.add(rail);
  for (let i = 0; i < 24; i++) { const g = R(new THREE.BoxGeometry(5, 3, 21.4), M.dark, 'upper', { xr: 'shell', sys: 'body' }); g.position.set(-188 + i * 10, 26.5, 0); root.add(g); }
  // charging handle
  const ch = R(profile([[-200, 14], [-120, 14], [-120, 19], [-196, 19], [-206, 22], [-212, 22], [-212, 14]], 12, { bevel: 1 }), M.alum, 'charging', { sys: 'lock' }); root.add(ch);
  // rear flip sight
  const rs = R(profile([[-160, 27], [-140, 27], [-142, 44], [-158, 44]], 16, { bevel: 1 }), M.dark, 'sights', { sys: 'body' }); root.add(rs);
  // dust cover (hinged at the bottom of the port)
  const dustHinge = new THREE.Group(); dustHinge.position.set(-34, -9, 13.8); root.add(dustHinge);
  const dust = R(new THREE.BoxGeometry(76, 17, 1.2), M.alum, 'dust', { sys: 'body' }); dust.position.set(0, 8.5, 0); dustHinge.add(dust);

  // barrel + barrel extension + nut
  const bExt = R(tube(26, 14, 7.5), M.steel, 'barrel', { xr: 'glass', sys: 'lock', cut: true }); bExt.position.x = -12; root.add(bExt);
  const bCh = R(tube(40, 12.5, 5.0), M.barrel, 'barrel', { xr: 'glass', sys: 'lock', cut: true }); bCh.position.x = 0; root.add(bCh);
  const bTube = R(tube(MUZ - 40, 8.4, 2.85), M.barrel, 'barrel', { xr: 'glass', sys: 'lock', cut: true }); bTube.position.x = 40; root.add(bTube);
  const hider = R(tube(HIDER - MUZ, 11, 4.5), M.dark, 'barrel', { xr: 'glass', sys: 'lock', cut: true }); hider.position.x = MUZ; root.add(hider);
  const nut = R(rod(18, 17, 20), M.alum, 'upper', { xr: 'shell', sys: 'body', cut: true }); nut.position.x = 62; root.add(nut);
  const hg = R(tube(170, 25, 21, 12), M.polymer, 'handguard', { xr: 'shell', sys: 'body', cut: true }); hg.position.x = 80; root.add(hg);
  // front sight base / gas block
  const fsb = R(profile([[GAS_X - 14, -12], [GAS_X + 14, -12], [GAS_X + 10, 12], [GAS_X + 6, 46], [GAS_X - 6, 46], [GAS_X - 10, 12]], 18, { bevel: 1.5 }), M.dark, 'gas', { xr: 'shell', sys: 'gas', cut: true });
  root.add(fsb);
  const fpost = R(new THREE.BoxGeometry(2.5, 12, 2.5), M.dark, 'sights', { sys: 'body' }); fpost.position.set(GAS_X, 50, 0); root.add(fpost);

  // gas tube (port → carrier key)
  const gasTube = R(tube(GAS_X - (-52), 2.4, 1.6, 12), M.steel, 'gas', { sys: 'gas' }); gasTube.position.set(-52, 13, 0); root.add(gasTube);
  const gasGlow = new THREE.Mesh(rod(1, 1.6, 10), new THREE.MeshBasicMaterial({ color: 0xd46cff, transparent: true, opacity: 0.9, blending: THREE.AdditiveBlending, depthWrite: false }));
  gasGlow.position.set(GAS_X, 13, 0); gasGlow.visible = false; root.add(gasGlow);

  // ── Lower receiver, grip, buffer tube, stock ─────────────────────────────
  const lowerPts = [[-195, -10], [4, -10], [4, -20], [0, -24], [0, -78], [-4, -82], [-74, -82], [-76, -42], [-124, -42], [-130, -36], [-190, -36], [-197, -20]];
  const lower = R(profile(lowerPts, 22, { bevel: 1.5 }), M.alum, 'lower', { xr: 'shell', sys: 'body', cut: true }); root.add(lower);
  const guard = R(profile([[-76, -42], [-74, -60], [-126, -60], [-124, -42], [-120, -42], [-120, -56], [-80, -56], [-80, -42]], 10, { bevel: 1 }), M.alum, 'lower', { xr: 'shell', sys: 'body', cut: true });
  root.add(guard);
  const grip = R(profile([[-122, -38], [-148, -38], [-182, -112], [-176, -124], [-156, -124], [-132, -64], [-126, -60]], 28, { bevel: 3 }), M.polymer, 'lower', { xr: 'shell', sys: 'body', cut: true });
  root.add(grip);
  const bTubeM = R(tube(-TUBE_END - 195 + 6, 15, 13.2), M.alum, 'stock', { xr: 'shell', sys: 'body', cut: true }); bTubeM.position.set(TUBE_END - 6, 0, 0); root.add(bTubeM);
  const stock = R(profile([[-300, 22], [-470, 26], [-478, 20], [-478, -60], [-468, -64], [-440, -50], [-330, -22], [-300, -18]], 34, { bevel: 4, holes: [[[-430, 0], [-460, 0], [-460, -38], [-430, -28]]] }), M.polymer, 'stock', { xr: 'shell', sys: 'body', cut: true });
  root.add(stock);
  // selector (left side)
  const selector = new THREE.Group(); selector.position.set(-112, -22, -11.5); root.add(selector);
  selector.add(R(new THREE.BoxGeometry(18, 4, 2), M.steel, 'selector', { sys: 'fire' }));
  // bolt catch (left side)
  const boltCatch = new THREE.Group(); boltCatch.position.set(-40, -16, -11.8); root.add(boltCatch);
  boltCatch.add(R(new THREE.BoxGeometry(14, 6, 1.6), M.steel, 'boltcatch', { sys: 'lock' }));
  // magazine release button (right)
  const mrel = R(new THREE.CylinderGeometry(4, 4, 3, 16), M.steel, 'lower', { sys: 'feed' }); mrel.rotation.x = Math.PI / 2; mrel.position.set(-8, -30, 12); root.add(mrel);

  // ── Fire control group ───────────────────────────────────────────────────
  const hammer = new THREE.Group(); hammer.position.set(HPIV.x, HPIV.y, 0); root.add(hammer);
  hammer.add(R(profile([[-5, -5], [5, -5], [6, 12], [4, 36], [-2, 40], [-6, 37], [-5, 10]], 7, { bevel: 0.8 }), M.steel, 'hammer', { sys: 'fire' }));
  const hSpring = R(new THREE.TorusGeometry(5.5, 0.6, 6, 18), M.spring, 'hammer', { sys: 'spring' }); hSpring.position.set(0, 0, 5); hammer.add(hSpring);
  const trigger = new THREE.Group(); trigger.position.set(-94, -30, 0); root.add(trigger);
  trigger.add(R(profile([[-3, 4], [26, 3], [26, -1], [3, -2], [3, -12], [1, -24], [-3, -27], [-5, -25], [-2, -12]], 6.5, { bevel: 0.6 }), M.steel, 'trigger', { sys: 'fire' }));
  const discon = new THREE.Group(); discon.position.set(-94, -30, 0); root.add(discon);
  discon.add(R(profile([[2, 2], [24, 4], [25, 7], [22, 7], [2, 4.5]], 3, { bevel: 0.3 }), M.steel, 'discon', { sys: 'fire' }));
  const autoSear = new THREE.Group(); autoSear.position.set(-136, -18, 0); root.add(autoSear);
  autoSear.add(R(new THREE.BoxGeometry(5, 10, 5), M.steel, 'autosear', { sys: 'fire' }));

  // ── Bolt carrier group ───────────────────────────────────────────────────
  const carrier = new THREE.Group(); root.add(carrier);
  const carBody = R(lathe([[CAR_REAR, 0], [CAR_REAR, 8], [CAR_REAR + 2, 9.25], [-6, 9.25], [-4, 8.3], [-4, 0]], 32), M.steel, 'carrier', { xr: 'glass', sys: 'lock', cut: true });
  carrier.add(carBody);
  const key = R(profile([[-96, 9], [-52, 9], [-52, 16], [-92, 16], [-96, 14]], 7, { bevel: 0.6 }), M.steel, 'carrier', { sys: 'gas' }); carrier.add(key);
  // firing pin (in carrier, rides with it)
  const fpin = R(lathe([[-86, 0], [-86, 1.9], [-60, 1.9], [-58, 3.1], [-55, 3.1], [-54, 1.6], [-2, 1.6], [-1, 0.8], [0.0, 0.6], [0.0, 0]], 16), M.steel, 'fpin', { sys: 'fire' });
  carrier.add(fpin);
  // bolt (translates relative to carrier after unlocking; rotates while unlocking)
  const bolt = new THREE.Group(); root.add(bolt);
  const boltBody = new THREE.Group(); bolt.add(boltBody);
  boltBody.add(R(lathe([[-62, 0], [-62, 6.5], [-30, 6.5], [-29, 7.4], [-13, 7.4], [-12, 6.2], [-9, 6.2], [-9, 0]], 28), M.steel, 'bolt', { sys: 'lock' }));
  for (let i = 0; i < 7; i++) {   // seven locking lugs (an 8th position is the extractor)
    const a = (i + 0.5) / 8 * Math.PI * 2;
    const l = R(new THREE.BoxGeometry(8.5, 2.6, 3.4), M.steel, 'bolt', { sys: 'lock' }); l.position.set(-4.3, Math.cos(a) * 7.2, Math.sin(a) * 7.2); l.rotation.x = -a; boltBody.add(l);
  }
  boltBody.add(R(lathe([[-9, 0], [-9, 5.6], [-0.2, 5.6], [0, 4.7], [0, 0]], 28), M.steel, 'bolt', { sys: 'lock' }));
  const camPin = R(new THREE.BoxGeometry(6, 18, 6), M.steel, 'bolt', { sys: 'lock' }); camPin.position.set(-36, 7, 0); boltBody.add(camPin);
  const extractor = R(profile([[-30, -1.6], [-0.5, -1.6], [0.6, 0.8], [-1, 2], [-30, 2]], 3, { bevel: 0.3 }), M.steel, 'extractor', { sys: 'feed' });
  extractor.position.set(0, 0, 5.8); boltBody.add(extractor);

  // buffer & spring
  const buffer = R(lathe([[-BUF_LEN, 0], [-BUF_LEN, 11.5], [-2, 11.5], [0, 9], [0, 0]], 24), M.steel, 'buffer', { sys: 'spring' }); root.add(buffer);
  const bSpring = R(springGeom(26, 11.2, 0.8), M.spring, 'buffer', { sys: 'spring' }); root.add(bSpring);

  // ── Magazine (curved, 30 rounds) ─────────────────────────────────────────
  const mag = new THREE.Group(); root.add(mag);
  const STRAIGHT = 45, CURVE_R = 260;
  const rowFrame = (L) => {           // rear-centre of the round at level L and its tilt
    const s = L * DY;
    if (s <= STRAIGHT) return { x: TOP_REAR_X - 0, y: TOP_Y - s, a: 0 };
    const phi = (s - STRAIGHT) / CURVE_R;
    return { x: TOP_REAR_X + CURVE_R * (1 - Math.cos(phi)), y: TOP_Y - STRAIGHT - CURVE_R * Math.sin(phi), a: phi };
  };
  {
    const back = [], front = [];
    for (let L = -0.9; L <= CAP + 3.2; L += 1) {
      const f = rowFrame(L), c = Math.cos(f.a), s = Math.sin(f.a);
      back.push([f.x - 5 * c, f.y - 5 * s]); front.push([f.x + 63 * c, f.y + 63 * s]);
    }
    const pts = [...front, ...back.reverse()];
    const body = R(profile(pts, 22, { bevel: 1 }), M.polymer, 'mag', { xr: 'glass', sys: 'feed', cut: true }); mag.add(body);
    const L = CAP + 3.2, f = rowFrame(L);
    const fp = R(new THREE.BoxGeometry(74, 5, 25), M.polymer, 'mag', { xr: 'glass', sys: 'feed', cut: true });
    fp.position.set(f.x + 29 * Math.cos(f.a), f.y + 29 * Math.sin(f.a) - 2, 0); fp.rotation.z = f.a; mag.add(fp);
  }
  const follower = R(profile([[0, 0], [58, 0], [58, -5], [0, -5]], 18, { bevel: 0.5 }), M.green, 'mag', { sys: 'feed' }); mag.add(follower);
  const mSpring = R(springGeom(8, 8, 0.5), M.spring, 'mag', { sys: 'spring' }); mSpring.scale.set(1, 2.6, 1.1); mag.add(mSpring);

  const mkRound = () => {
    const c = cartridge(CART.r556, M);
    c.traverse(o => { if (o.isMesh) { o.castShadow = true; o.userData.part = 'ammo'; xr.add(o, { sys: 'ammo' }); } });
    return c;
  };
  const magRounds = []; for (let i = 0; i < CAP; i++) { const r = mkRound(); mag.add(r); magRounds.push(r); }
  const chamberRound = mkRound(); root.add(chamberRound);
  const flyBullet = R(lathe(CART.r556.bulletPts), M.copper, 'ammo', { sys: 'ammo' }); flyBullet.visible = false; root.add(flyBullet);

  // ── Kinematics ────────────────────────────────────────────────────────────
  const tA = tPort + 0.3;                       // gas reaches the carrier key
  const tB = tA + 1.3, tBd = 16, tC = tB + tBd, tD = tC + 1.5, tRd = 40;
  const tBat = tD + tRd;
  const LOCK_T = 4;                              // hammer fall ("lock time")
  const cFire = (t, lockBack) => {
    if (t <= tA) return 0;
    if (t <= tB) { const u = t - tA; return 0.5 * 4.77 * u * u; }
    if (t <= tC) { const u = t - tB; return 4.03 + 6.2 * u - 0.5 * 0.169 * u * u; }
    if (t <= tD) return CTRAVEL - 0.6 * Math.sin(Math.PI * (t - tC) / 1.5);
    const u = clamp((t - tD) / tRd), c = CTRAVEL * (1 - Math.pow(u, 1.45));
    return lockBack ? Math.max(CATCH, c) : c;
  };
  const REL_D = 30;
  const carrierC = (t, c) => {
    if (c.mode === 'fire') return cFire(t, c.lockBack);
    if (c.mode === 'release') return t <= 0 ? CATCH : CATCH * (1 - Math.pow(clamp(t / REL_D), 1.45));
    return c.locked ? CATCH : 0;
  };
  const findT = (f, target, a, b, rising) => { for (let t = a; t <= b; t += 0.01) if (rising ? f(t) >= target : f(t) <= target) return t; return b; };
  const tEject = findT(t => cFire(t, false), UNLK + 49, tA, tD, true);
  const tStop = findT(t => cFire(t, true), CATCH + 0.01, tD, tBat, false);

  const trigPull = (t, c) => {
    if (c.mode !== 'fire' && c.mode !== 'dry') return 0;
    if (c.auto && c.chain) return c.release != null && t > c.release ? 1 - ease.out(seg(t, c.release, c.release + 10)) : 1;
    if (t < -45) return 0;
    if (t < -LOCK_T) return ease.inOut(seg(t, -45, -LOCK_T));
    const rel = c.auto ? (c.release ?? Infinity) : 50;
    if (t < rel) return 1;
    return 1 - ease.out(seg(t, rel, rel + 12));
  };

  const tmpV = new THREE.Vector3();
  function pose(t, c) {
    const cc = carrierC(t, c);
    const fired = c.mode === 'fire';
    const boltBack = Math.max(0, cc - UNLK);
    const rot = (22.5 * Math.PI / 180) * ease.inOut(seg(cc, FREE, UNLK));
    carrier.position.x = -cc;
    bolt.position.x = -boltBack; boltBody.rotation.x = rot;
    buffer.position.x = CAR_REAR - cc;
    const bRear = CAR_REAR - cc - BUF_LEN;
    bSpring.position.x = TUBE_END; setLen(bSpring, bRear - TUBE_END);
    fpin.position.x = fired && t >= -0.2 && t < 0.4 ? 0.9 : 0;

    // dust cover pops open on the first shot and stays open
    dustHinge.rotation.x = (c.dustOpen || (fired && t > tA)) ? -1.9 : 0;

    // gas pulse
    gasGlow.visible = fired && t > tPort && t < tB + 0.8;
    if (gasGlow.visible) {
      const u = seg(t, tPort, tA);
      const head = lerp(GAS_X, -52, u);
      gasGlow.position.x = head; gasGlow.scale.x = GAS_X - head + 0.01;
      gasGlow.material.opacity = 0.95 * (1 - seg(t, tA + 0.8, tB + 0.8));
    }

    // fire control
    const pull = trigPull(t, c);
    trigger.rotation.z = 0.16 * pull;          // nose down = tail (sear) drops, freeing the hammer
    discon.rotation.z = 0.16 * pull;
    let h;
    const cock = ease.inOut(seg(cc, 6, 45));
    if (fired) {
      if (t < -LOCK_T) h = c.chain ? H_COCKED + 0.08 : H_COCKED;
      else if (t < 0) h = lerp(H_COCKED, H_FIRED, ease.in(seg(t, -LOCK_T, 0)));
      else if (t < tC) h = lerp(H_FIRED, H_COCKED - 0.1, cock);
      else h = lerp(H_COCKED - 0.1, H_COCKED + 0.08, seg(t, tC, tC + 6));   // carrier leaves: hammer settles on the disconnector / auto sear
    } else if (c.mode === 'release') h = H_COCKED;
    else h = c.uncocked ? H_FIRED : H_COCKED;
    hammer.rotation.z = h;
    autoSear.rotation.z = c.auto ? 0.0 : 0.25;
    selector.rotation.z = c.auto ? -Math.PI / 2 : c.safe ? 0 : -Math.PI / 4;

    const locked = (fired && c.lockBack && t >= tStop - 6) || ((c.mode === 'rest' || c.mode === 'dry') && c.locked);
    boltCatch.position.y = -16 + (locked ? 3.5 : 0);

    // magazine stack + feeding
    const n0 = c.mag;
    const feeding = (fired && c.feeds && t > tD) || c.mode === 'release';
    const bf = -boltBack;
    const strip = feeding ? seg(bf, TOP_REAR_X - 1, 0) : 0;
    const rise = strip > 0 ? ease.out(seg(strip, 0.05, 0.35)) : 0;
    for (let i = 0; i < CAP; i++) {
      const r = magRounds[i];
      if (i >= n0) { r.visible = false; continue; }
      r.visible = true;
      const col = (n0 - 1 - i) % 2 ? 2.5 : -2.5;
      if (i === 0 && strip > 0) {
        const rearX = Math.max(TOP_REAR_X, bf);
        const ry = lerp(TOP_Y, 0, ease.inOut(seg(strip, 0.5, 0.97)));
        const ny = lerp(TOP_Y, 0, ease.inOut(seg(strip, 0.08, 0.6)));
        r.position.set(rearX, ry, lerp(col, 0, seg(strip, 0, 0.5))); r.rotation.z = Math.atan2(ny - ry, CART.r556.len);
        continue;
      }
      const f = rowFrame(strip > 0 ? i - rise : i);
      r.position.set(f.x, f.y, col); r.rotation.z = f.a;
    }
    const ff = rowFrame(strip > 0 ? n0 - rise : n0);
    follower.position.set(ff.x + 2, ff.y + 0.3, 0); follower.rotation.z = ff.a;
    const fb = rowFrame(CAP + 2.6);
    const sx = ff.x + 30 * Math.cos(ff.a), sy = ff.y - 5;
    const bx = fb.x + 30 * Math.cos(fb.a), by = fb.y;
    mSpring.position.set(bx, by, 0); mSpring.rotation.z = Math.atan2(sy - by, sx - bx);
    setLen(mSpring, Math.hypot(sx - bx, sy - by));

    // chambered round / spent case
    let showCase = c.chambered;
    if (fired) showCase = t < tEject;
    if (c.mode === 'release') showCase = false;
    chamberRound.visible = showCase;
    if (showCase) {
      chamberRound.position.set(-boltBack, 0, 0); chamberRound.rotation.z = 0;
      chamberRound.userData.parts.bullet.visible = !(fired && t >= 0);
    }
    flyBullet.visible = fired && t >= 0 && t < tE;
    if (flyBullet.visible) flyBullet.position.set(CART.r556.seat + ball.bullet(t).x, 0, 0);
    return { s: cc, boltBack, rot, pull };
  }

  const muzzleWorld = (v = new THREE.Vector3()) => { v.set(HIDER, 0, 0); root.localToWorld(v); return v; };
  const boreDir = (v = new THREE.Vector3()) => { v.set(1, 0, 0).transformDirection(root.matrixWorld); return v; };
  const portWorld = (v = new THREE.Vector3()) => { v.set(-30, 2, 14); root.localToWorld(v); return v; };
  const gasWorld = (v = new THREE.Vector3()) => { v.set(-110, 6, 12); root.localToWorld(v); return v; };
  void tmpV;

  const phases = [
    { t0: -45, t1: -LOCK_T, title: 'לחיצה על ההדק', text: 'הזנב האחורי של ההדק יורד ומשחרר את חריץ הפטיש. במצב "בודדת" המנתק נע יחד עם ההדק.' },
    { t0: -LOCK_T, t1: 0, title: 'נפילת הפטיש', text: 'קפיץ הפטיש מסובב אותו קדימה. הפטיש פוגע בקצה האחורי של הנוקר, שעובר דרך נושא הבריח. זמן הנעילה כ־4 מ״ש.' },
    { t0: 0, t1: tPort, title: 'הצתה', text: `הנוקר מועך את הפיקה. הלחץ מגיע לשיא של כ־${ball.peak.toFixed(0)} MPa, והקליע (4 גרם) מואץ בחריקה של 1:7.` },
    { t0: tPort, t1: tE, title: 'הקליע חולף על פני פתח הגז', text: `כ־${(tPort * 1000).toFixed(0)} µs אחרי ההצתה הקליע חולף על פני פתח הגז, ${GAS_X} מ״מ מפני הבריח. חלק מהגז בלחץ גבוה נכנס לצינור הגז ונע לאחור, אל מפתח הנושא.` },
    { t0: tE, t1: tA, title: 'יציאה מהלוע', text: `הקליע יוצא ב־${ball.vMuzzle} מ׳/ש׳, עם אנרגיה של כ־${ball.energy.toFixed(0)} ג׳אול. מפזר הלהבה מפזר את הגזים כדי להקטין את ההבזק. בקנה עדיין נשאר לחץ, ובזמן הזה הוא ממשיך להזין את צינור הגז.` },
    { t0: tA, t1: tB + 0.4, title: 'הגז דוחף את הנושא', text: 'הגז נכנס לתא שבין הבריח לנושא ופועל כבוכנה: הנושא נדחף לאחור והבריח עדיין נעול. אחרי 3.6 מ״מ של "תנועה חופשית" פין הזיזה מתחיל להחליק בחריץ.' },
    { t0: tB + 0.4, t1: tEject - 1, title: 'סיבוב ופתיחת הבריח', text: 'פין הזיזה מסובב את הבריח ב־22.5°. שבעת זיזי הנעילה משתחררים מהזיזים של הארכת הקנה, והבריח נמשך לאחור יחד עם הנושא. עודף הגז נפלט מחורי האוורור שבנושא.' },
    { t0: tEject - 1, t1: tEject + 2, title: 'חילוץ ופליטה', text: 'החולץ מושך את התרמיל החוצה. הפולט, בוכנה קפיצית בפני הבריח, דוחף את צידו השמאלי, והתרמיל נזרק ימינה וקדימה, לכיוון "שעה 3–4".' },
    { t0: tEject + 2, t1: tD, title: 'דריכת הפטיש ודחיסת הבולם', text: 'הנושא עובר מעל הפטיש ומטה אותו לאחור. הבולם נדחס לתוך שפופרת ההארכה, וקפיץ הבולם אוגר את אנרגיית התנועה.' },
    { t0: tD, t1: tBat - 4, title: 'חזרה והזנה', text: 'קפיץ הבולם דוחף את המערך קדימה. החלק התחתון של הבריח דוחף את הכדור העליון מתוך שפתי המחסנית אל כבשי ההזנה.' },
    { t0: tBat - 4, t1: tBat + 1, title: 'נעילה', text: 'הבריח נעצר מול הארכת הקנה. הנושא ממשיך ופין הזיזה מסובב את הבריח חזרה, והזיזים ננעלים. במצב "אוטומטי" הנושא פוגע ברגע הזה בתפס האוטומטי, והפטיש נופל שוב.' },
    { t0: tBat + 1, t1: 75, title: 'איפוס', text: 'שחרור ההדק מעביר את הפטיש מהמנתק אל חריץ ההדק: "קליק" האיפוס. בירי אוטומטי המחזור חוזר על עצמו כ־900 פעמים בדקה, כל עוד ההדק לחוץ.' },
  ];

  const parts = [
    ['carrier', 'נושא בריח', 'lock', 'מסה של כ־300 גרם שהגז דוחף. נושא את הנוקר ואת מפתח הגז, וחריץ הזיזה שבו מסובב את הבריח.'],
    ['bolt', 'בריח מסתובב', 'lock', 'שבעה זיזי נעילה, פין זיזה, חולץ ופולט. ננעל בהארכת הקנה ולכן הלחץ לא נשען על המכלול.'],
    ['gas', 'מערכת גזים', 'gas', 'פתח בקנה, בלוק גז וצינור דק שמוביל את הגז ישירות לנושא. זו "השפעה ישירה", בלי בוכנה.'],
    ['barrel', 'קנה והארכה', 'lock', '368 מ״מ (14.5″) עם חריקה של 1:7. הארכת הקנה כוללת את זיזי הנעילה.'],
    ['buffer', 'בולם וקפיץ בולם', 'spring', 'מסה וקפיץ בתוך שפופרת הקת. מאטים את המערך בסוף הרתע ודוחפים אותו קדימה.'],
    ['hammer', 'פטיש', 'fire', 'מסתובב על פין וקפיץ פיתול. נדרך על ידי הנושא בכל מחזור.'],
    ['trigger', 'הדק', 'fire', 'החלק האחורי שלו הוא חריץ שמחזיק את הפטיש.'],
    ['discon', 'מנתק', 'fire', 'במצב "בודדת" תופס את הפטיש אחרי כל ירייה, עד שמשחררים את ההדק.'],
    ['autosear', 'תפס אוטומטי', 'fire', 'במצב "אוטומטי" מחזיק את הפטיש ומשחרר אותו רק כשהנושא נעול לגמרי.'],
    ['selector', 'בורר', 'fire', 'מצבים: נצור / בודדת / אוטומטי. מסתובב 90° בין נצור לאוטומטי.'],
    ['fpin', 'נוקר', 'fire', 'מוט חופשי בתוך הנושא. הפטיש מכה בו והוא פוגע בפיקה.'],
    ['extractor', 'חולץ', 'feed', 'טופר על ראש הבריח שתופס את חריץ התרמיל.'],
    ['mag', 'מחסנית 30', 'feed', 'מחסנית מעוקלת בשתי שורות. העיקול מפצה על הצורה החרוטית של התרמיל.'],
    ['boltcatch', 'עצר בריח', 'lock', 'המוליך מרים אותו כשהמחסנית מתרוקנת, והבריח נשאר פתוח.'],
    ['dust', 'מכסה חלון פליטה', 'body', 'נפתח אוטומטית ביריה הראשונה ומגן מלכלוך.'],
    ['charging', 'ידית דריכה', 'lock', 'לא נעה בזמן הירי. משמשת לדריכה ידנית.'],
    ['ammo', 'תחמושת 5.56×45', 'ammo', 'קליע של 4 גרם (62 גריין) בתרמיל צווארוני באורך 44.7 מ״מ.'],
    ['upper', 'גוף עליון', 'body', 'אלומיניום 7075 עם מסילה עליונה וחלון פליטה.'],
    ['lower', 'גוף תחתון', 'body', 'כולל את בית המחסנית, מכלול ההדק וידית האחיזה.'],
    ['handguard', 'מגן ידיים', 'body', 'מבודד את היד מהחום של הקנה ושל צינור הגז.'],
    ['stock', 'קת ושפופרת', 'body', 'קת מתכווננת על שפופרת ההארכה, שבתוכה הבולם.'],
    ['sights', 'כוונות', 'body', 'כוונת אחורית מתקפלת ודגנית בבסיס הכוונת הקדמית.'],
  ].map(([key, name, sys, desc]) => ({ key, name, sys, desc }));

  const specs = [
    ['קליבר', '5.56×45 נאט״ו'], ['מנגנון', 'גז ישיר, בריח מסתובב'], ['קיבולת', '30+1'], ['אורך קנה', '368 מ״מ'],
    ['מהלך נושא', `${CTRAVEL} מ״מ`], ['מהירות לוע', `${ball.vMuzzle} מ׳/ש׳`], ['לחץ שיא (מודל)', `${ball.peak.toFixed(0)} MPa`],
    ['זמן בקנה', `${(ball.tExit * 1000).toFixed(0)} µs`], ['קצב אש (אוטו׳)', `≈${Math.round(60000 / (tBat + LOCK_T))} כד׳/דקה`], ['אנרגיית לוע', `${ball.energy.toFixed(0)} J`],
  ];

  const events = (c) => {
    if (c.mode === 'fire') {
      const ev = [{ t: -LOCK_T, type: 'sear' }, { t: 0, type: 'shot' }, { t: tE, type: 'muzzle' }, { t: tB, type: 'gasvent' }, { t: tEject, type: 'eject' }, { t: tC, type: 'bufferhit' }];
      ev.push(c.lockBack ? { t: tStop, type: 'lockback' } : { t: tBat, type: 'battery' });
      if (!c.auto) ev.push({ t: 50 + 6, type: 'reset' });
      return ev;
    }
    if (c.mode === 'release') return [{ t: REL_D, type: 'battery' }];
    if (c.mode === 'dry') return [{ t: -LOCK_T, type: 'dryclick' }];
    return [];
  };
  const timeline = (c) => c.mode === 'release' ? { start: -2, end: REL_D + 4 } : c.mode === 'dry' ? { start: -45, end: 60 }
    : c.auto ? { start: c.chain ? -LOCK_T : -45, end: c.lockBack ? tStop + 6 : tBat } : { start: -45, end: 75 };

  const setMagOut = (u) => { mag.position.set(u * 10, -u * 220, 0); mag.rotation.z = u * 0.08; };

  return {
    id: 'rifle', name: 'רובה M4', hud: 'M4 · 5.56×45 · DIRECT GAS', title: 'קרבין 5.56, גז ישיר ובריח מסתובב',
    desc: 'קרבין במידות M4 עם קנה 14.5″. גז מפתח הקנה נע בצינור ישירות אל נושא הבריח, דוחף אותו לאחור ומסובב את הבריח. בורר בודדת / אוטומטי.',
    root, ball, capacity: CAP, specs, parts, phases, events, timeline, pose, setMagOut,
    muzzleWorld, boreDir, portWorld, gasWorld, ejectCase: chamberRound,
    slideS: (t) => cFire(t, false), slideMax: CTRAVEL, cycleEnd: tBat, lockTime: LOCK_T,
    ejectVel: () => new THREE.Vector3(0.8 + Math.random() * 0.8, 1.6 + Math.random() * 0.6, 5.2 + Math.random() * 1.2),
    camera: { target: new THREE.Vector3(-20, -20, 0), pos: new THREE.Vector3(-20, 85, 1120) },
    grip: new THREE.Vector3(-160, -70, 0), targetDist: 25000, flip: 0.05, cyclicAuto: true,
    labels: { s: 'נושא' },
  };
}
