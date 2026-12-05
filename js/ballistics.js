// Interior ballistics model (lumped-parameter, educational).
// The chamber pressure is a smooth curve p(t) = Pm·(t/tp)^a·e^{a(1-t/tp)}.
// Its amplitude Pm is solved so that the bullet leaves the muzzle at the
// published velocity. The bullet is integrated with Newton's 2nd law: m·dv/dt = p·A.
// After the bullet exits, the bore blows down exponentially (tau).

export function solveBallistics({ mass, bore, travel, vMuzzle, tp, a, tau = 0.25, gasPortAt = null }) {
  const A = Math.PI * (bore / 2000) ** 2;          // m²
  const L = travel / 1000;                          // m
  const dt = 1e-7;                                  // s

  const shape = t => { const r = t / tp; return Math.pow(r, a) * Math.exp(a * (1 - r)); };
  const run = (Pm, record) => {
    let t = 0, x = 0, v = 0, rows = record ? [] : null, step = 0;
    while (x < L && t < 0.01) {
      const p = Pm * shape(t);
      const acc = p * A / mass;
      v += acc * dt; x += v * dt; t += dt;
      if (record && (step++ % 20 === 0)) rows.push([t * 1000, x * 1000, v, p / 1e6]);
    }
    if (record) rows.push([t * 1000, x * 1000, v, Pm * shape(t) / 1e6]);
    return { v, t, rows };
  };
  let lo = 1e6, hi = 2e9;
  for (let i = 0; i < 60; i++) { const mid = (lo + hi) / 2; (run(mid).v < vMuzzle ? lo = mid : hi = mid); }
  const Pm = (lo + hi) / 2;
  const r = run(Pm, true);
  const tExit = r.t * 1000;                         // ms
  const pExit = Pm * shape(r.t) / 1e6;
  const rows = r.rows;

  // Lookup helpers (t in ms)
  const bullet = tms => {
    if (tms <= 0) return { x: 0, v: 0 };
    if (tms >= tExit) return { x: travel + (tms - tExit) * vMuzzle, v: vMuzzle };
    let i = 0, j = rows.length - 1;
    while (j - i > 1) { const m = (i + j) >> 1; rows[m][0] < tms ? i = m : j = m; }
    const A0 = rows[i], B0 = rows[j], f = (tms - A0[0]) / ((B0[0] - A0[0]) || 1);
    return { x: A0[1] + (B0[1] - A0[1]) * f, v: A0[2] + (B0[2] - A0[2]) * f };
  };
  const pressure = tms => {
    if (tms <= 0) return 0;
    if (tms <= tExit) return Pm * shape(tms / 1000) / 1e6;
    return pExit * Math.exp(-(tms - tExit) / tau);
  };
  let tPort = null;
  if (gasPortAt != null) { for (const row of rows) if (row[1] >= gasPortAt) { tPort = row[0]; break; } }
  const peak = Pm / 1e6;
  const energy = 0.5 * mass * vMuzzle * vMuzzle;
  return { tPeak: tp * 1000, tExit, peak, pExit, energy, bullet, pressure, tPort, vMuzzle, travel };
}
