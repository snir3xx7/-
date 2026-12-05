// Field guide UI: categories → items → real 3D model + spec / parts / strip / grip / sights / ranges / safety.
import { CATS, ITEMS, MODELS, CREDITS, SIGHTS, GRIPS, SAFETY } from './catalog.js';

const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
// "7.62×39" inside Hebrew text flips to "39×7.62" under the bidi algorithm: isolate it as LTR
const fx = s => esc(s).replace(/\d[\d.,]*\s?×\s?\d[\d.,]*/g, m => `<bdi dir="ltr">${m}</bdi>`);
const root = $('#guide');
const byId = Object.fromEntries(ITEMS.map(i => [i.id, i]));
const LAB_KIND = { pistol: 'נוקר', compact: 'נוקר', m1911: 'פטיש SA', m92: 'פטיש DA/SA', ppk: 'מחלק חופשי', rifle: 'AR-15' };

let started = false, viewer = null, viewerP = null, item = null, cat = 'glock', tab = 'data', mode = 'normal', partsRef = [];

// ── Silhouettes (placeholder art + grip diagrams) ────────────────────────────
const SIL = {
  pistol: `<svg viewBox="0 0 300 200"><path class="sb" d="M30 40H272V80H30Z"/><path class="sb" d="M40 80H250V96H150Q146 116 126 118H112L104 104H100L108 176Q108 186 98 186H62Q52 186 50 176L36 96Z"/><path class="sh" d="M114 96H144Q142 110 128 110H118Z"/><path class="sl" d="M126 97q3 6 0 11"/><path class="sl" d="M200 44v32M212 44v32M224 44v32"/></svg>`,
  rifle: `<svg viewBox="0 0 520 200"><path class="sb" d="M20 70H70L120 82H150V70H330V96H150L140 104H122L70 118H20Z"/><path class="sb" d="M150 60H190L196 52H230V60H330V96H150Z"/><path class="sb" d="M330 72H470V82H330Z"/><path class="sb" d="M400 58H412V72H400Z"/><path class="sb" d="M198 96H240L246 170L216 172Z"/><path class="sb" d="M152 96H178L170 146H148Z"/><path class="sh" d="M184 98H202Q200 112 190 112H186Z"/></svg>`,
  mg: `<svg viewBox="0 0 520 200"><path class="sb" d="M20 66H90L130 80H360V100H130L90 116H20Z"/><path class="sb" d="M130 62H330V80H130Z"/><path class="sb" d="M360 78H500V86H360Z"/><path class="sb" d="M150 100H176L168 148H146Z"/><path class="sl" d="M420 86L400 176M420 86L446 176"/><path class="sb" d="M230 100H262V140H230Z"/></svg>`,
  sniper: `<svg viewBox="0 0 520 200"><path class="sb" d="M20 70H90L120 84H340V100H120L90 120H20Z"/><path class="sb" d="M160 46H300V60H160Z"/><path class="sb" d="M150 40H170V66H150ZM290 40H312V66H290Z"/><path class="sb" d="M120 66H340V84H120Z"/><path class="sb" d="M340 76H470V84H340Z"/><path class="sb" d="M470 70H500V90H470Z"/><path class="sb" d="M140 100H166L158 150H136Z"/><path class="sl" d="M400 84L380 176M400 84L424 176"/></svg>`,
  gren: `<svg viewBox="0 0 300 200"><circle class="sb" cx="140" cy="120" r="62"/><path class="sb" d="M124 48H156V62H124Z"/><path class="sb" d="M156 52Q196 60 200 120L190 122Q186 72 154 62Z"/><circle class="sl" cx="112" cy="54" r="12"/></svg>`,
};
const GRIP_PTS = {
  pistol: [[46, 90], [104, 140], [74, 150], [196, 88], [124, 104]],
  rifle: [[24, 92], [96, 66], [166, 124], [300, 92], [192, 106]],
  mg: [[430, 130], [24, 90], [60, 70], [480, 80]],
  sniper: [[410, 130], [250, 92], [70, 80], [184, 98]],
  gren: [[196, 100], [112, 54], [150, 120], [60, 160]],
};
const silOf = it => it.c === 'gren' ? 'gren' : it.c === 'mg' ? 'mg' : it.c === 'sniper' ? 'sniper' : it.c === 'rifle' ? 'rifle' : 'pistol';

function gripSVG(kind) {
  const pts = GRIP_PTS[kind] || [], base = SIL[kind === 'sniper' ? 'sniper' : kind];
  const vb = base.match(/viewBox="([^"]+)"/)[1];
  const inner = base.replace(/^<svg[^>]*>|<\/svg>$/g, '');
  return `<svg viewBox="${vb}" class="gripsvg">${inner}${pts.map(([x, y], i) => `<g class="pin" data-i="${i}"><circle cx="${x}" cy="${y}" r="11"/><text x="${x}" y="${y + 4}">${i + 1}</text></g>`).join('')}</svg>`;
}

function sightSVG(kind) {
  const tgt = `<g filter="url(#blur)"><circle cx="100" cy="64" r="34" fill="#f3ead3" stroke="#2a2114" stroke-width="3"/><circle cx="100" cy="64" r="20" fill="none" stroke="#2a2114" stroke-width="3"/><circle cx="100" cy="64" r="8" fill="#2a2114"/></g>`;
  const defs = `<defs><filter id="blur"><feGaussianBlur stdDeviation="1.6"/></filter><filter id="blur2"><feGaussianBlur stdDeviation="3"/></filter></defs>`;
  const body = {
    notch: `${tgt}<g filter="url(#blur)"><path d="M10 100H88V160H10ZM112 100H190V160H112Z" fill="#1d1810"/></g><path d="M93 100H107V170H93Z" fill="#111"/><circle cx="100" cy="106" r="3" fill="#e9f7d0"/>`,
    ap: `${tgt}<path d="M93 98H107V180H93Z" fill="#111"/><g filter="url(#blur2)"><circle cx="100" cy="100" r="88" fill="none" stroke="#1d1810" stroke-width="60"/></g>`,
    ak: `${tgt}<g filter="url(#blur)"><path d="M10 104H84Q86 128 100 128Q114 128 116 104H190V170H10Z" fill="#1d1810"/></g><path d="M94 102H106V180H94Z" fill="#111"/>`,
    reddot: `${tgt}<rect x="24" y="12" width="152" height="150" rx="18" fill="none" stroke="#1d1810" stroke-width="12"/><circle cx="100" cy="64" r="4.5" fill="#e2261b"/><circle cx="100" cy="64" r="9" fill="#e2261b" opacity=".25"/>`,
    scope: `<circle cx="100" cy="95" r="86" fill="#efe6cf"/><g transform="translate(0 31)">${tgt.replace('filter="url(#blur)"', '')}</g><path d="M14 95H186M100 9V181" stroke="#111" stroke-width="1.4"/><path d="M14 95H70M130 95H186M100 9V65M100 125V181" stroke="#111" stroke-width="4"/>${[-24, -16, -8, 8, 16, 24].map(d => `<circle cx="${100 + d}" cy="95" r="1.8"/><circle cx="100" cy="${95 + d}" r="1.8"/>`).join('')}<circle cx="100" cy="95" r="86" fill="none" stroke="#111" stroke-width="10"/>`,
    none: `<path d="M30 160Q100 10 176 150" fill="none" stroke="currentColor" stroke-width="3" stroke-dasharray="8 7"/><circle cx="30" cy="160" r="10" fill="currentColor"/><path d="M160 166H196V178H160Z" fill="currentColor"/>`,
  }[kind];
  return `<svg viewBox="0 0 200 190" class="sightsvg">${defs}${body}</svg>`;
}

// ── Rendering ────────────────────────────────────────────────────────────────
function renderCats() {
  $('#gCats').innerHTML = CATS.map(([k, n]) => `<button class="chip${k === cat ? ' on' : ''}" data-c="${k}">${n}<i class="mono">${ITEMS.filter(i => i.c === k).length}</i></button>`).join('');
  $('#gItems').innerHTML = ITEMS.filter(i => i.c === cat).map(i =>
    `<button class="gitem${item && i.id === item.id ? ' on' : ''}" data-id="${i.id}"><b>${fx(i.n)}</b><small class="mono">${fx(i.hud)}</small>${i.m ? '<em>3D</em>' : i.lab ? '<em class="lab">מעבדה</em>' : ''}</button>`).join('');
}

function renderInfo() {
  const it = item, M = MODELS[it.m || it.px] || {};
  $('#gTitle').textContent = it.t; $('#gHud').textContent = it.hud; $('#gDesc').innerHTML = fx(it.d);
  const T = $('#gTab');
  if (tab === 'data') {
    T.innerHTML = `<div class="specs">${it.s.map(([l, v, u]) => `<div><small>${fx(l)}</small><b>${fx(v)} <u>${fx(u)}</u></b></div>`).join('')}</div>`;
  } else if (tab === 'parts') {
    const parts = it.m ? (M.parts || []) : [];
    partsRef = parts;
    T.innerHTML = parts.length
      ? `<p class="hint">הקש על חלק ברשימה או על המודל עצמו. השאר יהפכו לשקופים.</p><div class="plist">${parts.map((p, i) => `<button data-p="${i}"><b>${fx(p.n)}</b><span>${fx(p.d)}</span></button>`).join('')}</div>`
      : `<p class="hint">${it.m ? 'המודל של הפריט הזה הוא גוף אחד, בלי חלקים נפרדים.' : 'אין מודל עם חלקים לפריט הזה.'}${it.lab ? ` במעבדת הירי יש מודל מכני מלא (${LAB_KIND[it.lab]}) עם רנטגן וחתך.` : ''}</p>`;
  } else if (tab === 'strip') {
    const steps = stepsOf(it);
    T.innerHTML = steps.length
      ? `<div class="stripbar"><button class="btn" data-x="1">פירוק ▶</button><button class="btn" data-x="0">◀ הרכבה</button><span class="grow"></span><small>הקש על שלב כדי לעצור בו</small></div><ol class="steps">${steps.map((s, i) => `<li data-s="${i}">${fx(s)}</li>`).join('')}</ol><p class="hint">ההרכבה היא אותם שלבים בסדר הפוך. בסוף בודקים תקינות: דריכה, לחיצה על ההדק לכיוון בטוח, וחזרה של המחלק או הבריח למקום.</p>`
      : `<p class="hint">אין לפריט הזה מודל לפירוק.${it.lab ? ' במעבדת הירי אפשר לפרק את הדגם המכני (כפתור "פירוק").' : ''}</p>`;
  } else if (tab === 'grip') {
    const g = GRIPS[it.grip];
    T.innerHTML = `<h4>${fx(g.t)}</h4>${gripSVG(it.grip)}<ol class="pts">${g.pts.map(([a, b], i) => `<li data-i="${i}"><b>${fx(a)}</b> ${fx(b)}</li>`).join('')}</ol>`;
  } else if (tab === 'sight') {
    const s = SIGHTS[it.sight];
    T.innerHTML = `<h4>${fx(s.t)}</h4>${sightSVG(it.sight)}<ul class="pts">${s.d.map(x => `<li>${fx(x)}</li>`).join('')}</ul>`;
  } else if (tab === 'range') {
    const max = Math.max(...it.r.map(r => r[2])) * 1.15;
    const ticks = niceTicks(max);
    T.innerHTML = `<div class="ranges">${it.r.map(([l, txt, m]) => `<div class="rg"><small>${fx(l)}</small><div class="bar"><i style="width:${(m / max * 100).toFixed(1)}%"></i><b>${fx(txt)}</b></div></div>`).join('')}
      <div class="axis">${ticks.map(t => `<span style="inset-inline-start:${(t / max * 100).toFixed(1)}%">${t >= 1000 ? (t / 1000) + ' ק״מ' : t + ' מ׳'}</span>`).join('')}</div></div>
      <p class="hint">${it.c === 'gren' ? 'רסיסים בודדים עלולים לעוף רחוק בהרבה מרדיוס הפגיעה. לכן מטילים רק ממחסה, ומוודאים שאין כוחות ידידותיים בכל הגזרה.' : max > 200 ? 'טווח יעיל הוא מרחק שבו יורה מיומן פוגע בעקביות, לא המרחק המרבי שהקליע מגיע אליו: קליע רובה עלול לעוף 3–4 ק״מ. ב־300 מ׳ אדם נראה בגובה של כוונן הרובה.' : 'טווח יעיל הוא מרחק שבו יורה מיומן פוגע בעקביות, לא המרחק המרבי שהקליע מגיע אליו. קליע 9 מ״מ יכול לעוף יותר מ־2 ק״מ.'}</p>`;
  } else if (tab === 'safety') {
    T.innerHTML = `<ol class="rules">${SAFETY.map(([a, b]) => `<li><b>${fx(a)}</b><span>${fx(b)}</span></li>`).join('')}</ol><p class="hint">הדף הוא חומר רקע. טיפול בנשק אמיתי רק בהדרכה מוסמכת ולפי החוק.</p>`;
  }
  $$('#gTabs button').forEach(b => b.classList.toggle('on', b.dataset.t === tab));
  const c = CREDITS[it.m || it.px];
  $('#gCredit').innerHTML = c ? `מודל: <b>${fx(c[0])}</b> מאת ${fx(c[1])} (Sketchfab), רישיון ${fx(c[2])}${it.px ? ' · מוצג להמחשה בלבד' : ''}` : '';
}
function niceTicks(max) {
  const step = [5, 10, 25, 50, 100, 200, 250, 500, 1000].find(s => max / s <= 5) || 1000;
  const out = []; for (let t = 0; t <= max; t += step) out.push(t); return out;
}
function stepsOf(it) {
  if (!it.m) return [];
  const M = MODELS[it.m];
  return M.steps || (M.parts || []).filter(p => p.ex && p.s).map(p => p.s);
}

async function getViewer() {
  if (!viewerP) viewerP = import('./viewer.js').then(({ createViewer }) => {
    viewer = createViewer($('#gView'), {
      onPick: i => { if (i >= 0) { tab = 'parts'; renderInfo(); } markPart(i); },
      onStep: (i, e, to) => {
        $$('#gTab .steps li').forEach((li, k) => li.classList.toggle('on', k === i && e > 0));
        $('#gStep').textContent = e > 0 && e < 1 ? `${i + 1}/${stepsOf(item).length}` : '';
        $('#gExplode').classList.toggle('on', to > 0);
      },
      onState: s => {
        if (s === 'loading' || s === 'ready' || s === 'error') $('#gView').classList.toggle('loading', s === 'loading');
        if (s === 'bg-loading') $('#gView').classList.add('loading');
        if (s === 'bg-ready' || s === 'bg-error') $('#gView').classList.remove('loading');
        if (s === 'bg-error') { $('#gBg').value = 'studio'; $('#gStep').textContent = 'הרקע לא נטען'; }
      },
    });
    const saved = localStorage.getItem('guideBg');
    if (saved && saved !== 'studio') { $('#gBg').value = saved; viewer.setBackdrop(saved).catch(() => {}); }
    return viewer;
  });
  return viewerP;
}
function markPart(i) {
  $$('#gTab .plist button').forEach((b, k) => b.classList.toggle('on', k === i));
  const p = partsRef[i];
  $('#gPick').textContent = p ? p.n : ''; $('#gPick').classList.toggle('on', !!p);
}

function realLen(it) {
  const row = it.s.find(r => r[0] === 'אורך כולל');
  const mm = row && parseFloat(String(row[1]).replace(/[^\d.]/g, ' ').trim().split(/\s+/)[0]);
  return mm > 50 ? mm / 1000 : it.c === 'gren' ? 0.11 : it.c === 'pistol' || it.c === 'glock' || it.c === 'sw' ? 0.19 : 0.9;
}
async function select(id, push = true) {
  item = byId[id] || ITEMS[0]; cat = item.c;
  renderCats(); renderInfo();
  if (push) history.replaceState(null, '', '#guide/' + item.id);
  const key = item.m || item.px, M = MODELS[key];
  const V = $('#gView');
  V.classList.toggle('nomodel', !M);
  $('#gPh').innerHTML = M ? '' : `${SIL[silOf(item)]}<p>אין מודל תלת־ממדי פתוח לפריט הזה.${item.lab ? `<br>המנגנון שלו (${LAB_KIND[item.lab]}) מודגם במלואו במעבדת הירי.` : ''}</p>`;
  $('#gProxy').textContent = item.px ? `מודל להמחשה: ${byId[item.px]?.n || ''}` : '';
  $('#gLab').hidden = !item.lab; $('#gLab').textContent = item.more ? 'פתח במעבדת הירי ▸' : 'ירי ורנטגן במעבדה ▸';
  $('#gClips').innerHTML = (item.m && M?.clips || []).map(([c, n]) => `<button class="btn" data-clip="${c}">${n}</button>`).join('');
  $('#gExplode').hidden = $('#gAssemble').hidden = !(item.m && stepsOf(item).length);
  markPart(-1);
  if (!M || !started) return;
  const v = await getViewer();
  if (item.id !== id && byId[id]) return;
  try {
    await v.load({ ...M, f: './' + M.f, parts: item.m ? M.parts : [], steps: M.steps, realLen: realLen(item.px ? byId[item.px] : item) });
  } catch (err) {
    // file missing / offline / blocked: show the silhouette and say so instead of an empty box
    console.warn('model failed', M.f, err);
    if (item.id !== id) return;
    V.classList.remove('loading'); V.classList.add('nomodel');
    $('#gPh').innerHTML = `${SIL[silOf(item)]}<p>המודל לא נטען. בדוק את החיבור ונסה שוב.</p><button class="btn" id="gRetry">נסה שוב</button>`;
    $('#gRetry').onclick = () => select(id, false);
    return;
  }
  v.setMode(mode);
}

// ── Events ───────────────────────────────────────────────────────────────────
root.addEventListener('click', e => {
  const b = e.target.closest('button, li[data-s], .pin, .pts li[data-i]');
  if (!b) return;
  if (b.dataset.c) { cat = b.dataset.c; select(ITEMS.find(i => i.c === cat).id); }
  else if (b.dataset.id) select(b.dataset.id);
  else if (b.dataset.t) { tab = b.dataset.t; renderInfo(); }
  else if (b.dataset.p !== undefined) { const i = +b.dataset.p; const on = b.classList.contains('on'); viewer?.select(on ? -1 : i); markPart(on ? -1 : i); }
  else if (b.dataset.x !== undefined) viewer?.setExplode(+b.dataset.x);
  else if (b.dataset.s !== undefined) viewer?.setExplode((+b.dataset.s + 1) / stepsOf(item).length);
  else if (b.dataset.clip) viewer?.playClip(b.dataset.clip);
  else if (b.classList.contains('pin') || b.dataset.i !== undefined) {
    const i = b.dataset.i;
    $$('#gTab .pin').forEach(p => p.classList.toggle('on', p.dataset.i === i));
    $$('#gTab .pts li').forEach(p => p.classList.toggle('on', p.dataset.i === i));
  }
  else if (b.id === 'gExplode') viewer?.setExplode(viewer.explodeTo > 0 ? 0 : 1);
  else if (b.id === 'gAssemble') viewer?.setExplode(0);
  else if (b.id === 'gXray') { mode = mode === 'xray' ? 'normal' : 'xray'; b.classList.toggle('on', mode === 'xray'); $('#gView').classList.toggle('xray', mode === 'xray'); viewer?.setMode(mode); }
  else if (b.id === 'gReset') { viewer?.select(-1); markPart(-1); viewer?.frame(); }
  else if (b.id === 'gLab') {
    window.dispatchEvent(new CustomEvent('lab:select', { detail: item.lab }));
    $('#stage').scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
});
$('#gBg').addEventListener('change', e => {
  localStorage.setItem('guideBg', e.target.value);
  $('#gStep').textContent = '';
  viewer?.setBackdrop(e.target.value).catch(() => {});
});
$$('[data-go]').forEach(b => b.onclick = () => document.getElementById(b.dataset.go).scrollIntoView({ behavior: 'smooth', block: 'start' }));

// lazy start: nothing (models included) is fetched until the guide is close to the screen
const want = (location.hash.match(/^#guide\/([\w-]+)/) || [])[1];
select(want || 'g17', false);
new IntersectionObserver((es, io) => {
  if (!es[0].isIntersecting) return;
  io.disconnect(); started = true; select(item.id, false).catch(console.error);
}, { rootMargin: '150px 0px' }).observe($('#gView'));
if (want) setTimeout(() => root.scrollIntoView({ block: 'start' }), 300);
window.__guide = { select, get viewer() { return viewer; }, get item() { return item; } };
