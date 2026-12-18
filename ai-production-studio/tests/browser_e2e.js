// Browser end-to-end test: drives the real UI with Playwright (Chromium).
// Usage: node tests/browser_e2e.js <workdir> <inputs-dir>
// Starts its own studio server (port 8822) with a fresh data folder inside <workdir>.
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
const WORK = path.resolve(process.argv[2] || "/tmp/studio-browser");
const INPUTS = path.resolve(process.argv[3] || path.join(WORK, "inputs"));
const DATA = path.join(WORK, "data");
const SHOTS = path.join(WORK, "screens");
const PORT = 8822;
const PY = fs.existsSync(path.join(ROOT, ".venv/bin/python")) ? path.join(ROOT, ".venv/bin/python") : "python3";
const results = [];
let server = null;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function ok(name, cond, detail = "") {
  results.push({ name, ok: !!cond, detail });
  console.log((cond ? "PASS " : "FAIL ") + name + (detail ? " — " + detail : ""));
  if (!cond) throw new Error("FAILED: " + name + " " + detail);
}

async function startServer() {
  try { fs.unlinkSync(path.join(DATA, ".launch-url")); } catch (e) {}
  server = spawn(PY, ["-m", "backend.app"], {
    cwd: ROOT, env: { ...process.env, STUDIO_DATA: DATA, STUDIO_PORT: String(PORT) },
    stdio: ["ignore", fs.openSync(path.join(WORK, "browser-server.log"), "a"), "inherit"],
  });
  for (let i = 0; i < 100; i++) {
    if (fs.existsSync(path.join(DATA, ".launch-url"))) {
      await sleep(400);
      return fs.readFileSync(path.join(DATA, ".launch-url"), "utf8").trim();
    }
    await sleep(200);
  }
  throw new Error("server did not start");
}
async function stopServer(hard) {
  if (!server) return;
  const p = server;
  server = null;
  const done = new Promise((r) => p.on("exit", r));
  p.kill(hard ? "SIGKILL" : "SIGTERM");
  await done;
}

async function chat(page, text, expect) {
  const box = page.getByLabel("הודעה למפיק").last();
  await box.fill(text);
  await box.press("Enter");
  await page.locator(".msg.producer").filter({ hasText: expect }).last().waitFor({ timeout: 60000 });
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  fs.rmSync(DATA, { recursive: true, force: true });
  let launch = await startServer();
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e) + " @ " + String(e.stack).slice(0, 600)));
  page.on("dialog", (d) => d.accept());
  const shot = (n) => page.screenshot({ path: path.join(SHOTS, n + ".png"), fullPage: false });
  try {
    // --- session gate: the bare URL without the launch token is refused
    const bare = await (await ctx.newPage());
    await bare.goto(`http://127.0.0.1:${PORT}/`);
    await bare.waitForTimeout(800);
    ok("without the launch link the API is locked", (await bare.content()).includes("Start-Studio"));
    await bare.close();

    await page.goto(launch);
    // --- simple screen: one box, attachments, my productions with progress, estimate and cancel
    await page.getByText("מה נפיק היום?").waitFor();
    ok("simple screen hides the advanced tools", !(await page.getByText("פרויקטי דמו").isVisible().catch(() => false)));
    await shot("00-simple");
    const setEngine = (e) => page.evaluate((v) => fetch("/api/settings", { method: "PATCH",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ video_engine: v }) }), e);
    await setEngine("demo");
    await page.fill(".hero-input", "ספל קפה חם על שולחן עץ ליד חלון, אור בוקר");
    await page.setInputFiles('.attach input[type="file"]', path.join(INPUTS, "object_ref.png"));
    await page.getByText("object_ref.png").waitFor();
    ok("the agent decides by default: a file's role is 'auto' and length/format are tucked away",
      (await page.locator(".att select").inputValue()) === "auto" && !(await page.locator(".hero-opts").isVisible()));
    await page.locator(".att select").selectOption("object");
    await page.click("button.go");
    await page.locator(".prod-card").first().waitFor({ timeout: 60000 });
    await page.locator(".prod-card .pill.k-ok").first().waitFor({ timeout: 300000 });
    await shot("00b-delivered");
    ok("one box + attached picture → delivered film on the simple screen",
      await page.locator(".prod-card video").first().isVisible());
    await page.fill(".hero-input", "שקיעה על הים, גלים רגועים");
    await page.click(".hero-more > summary");
    await page.locator(".hero-opts select").first().selectOption("60");
    await page.click("button.go");
    const cancelBtn = page.getByRole("button", { name: "⏹ בטל הפקה" }).first();
    await cancelBtn.waitFor({ timeout: 60000 });
    ok("a running production shows an estimate", await page.locator(".prod-card .eta").first().isVisible().catch(() => false)
      || await page.locator(".prod-card .now").first().isVisible());
    await cancelBtn.click();
    await page.locator(".prod-card .pill.k-off", { hasText: "בוטל" }).first().waitFor({ timeout: 60000 });
    ok("cancel stops a running production", true);
    // --- my productions: a grid of thumbnails, search, open on click, hide and bring back (nothing deleted)
    await page.goto(launch.replace(/launch.*/, "#/my"));
    await page.locator(".prod-tile").first().waitFor({ timeout: 30000 });
    const tiles0 = await page.locator(".prod-tile").count();
    await page.fill(".prod-tools input", "ספל קפה");
    await page.waitForTimeout(300);
    const found = await page.locator(".prod-tile").count();
    await page.locator(".prod-tile").first().click();
    await page.locator(".prod-card video").first().waitFor({ timeout: 10000 });
    await shot("00c-my-grid");
    await page.getByRole("button", { name: "🗂 הסתר" }).first().click();
    await page.waitForTimeout(1500);
    const afterHide = await page.locator(".prod-tile").count();
    await page.locator(".prod-tools input[type=checkbox]").check();
    await page.locator(".prod-tile").first().click();
    await page.getByRole("button", { name: "↩ החזר לרשימה" }).first().click();
    await page.waitForTimeout(1500);
    await page.locator(".prod-tools input[type=checkbox]").uncheck();
    await page.fill(".prod-tools input", "");
    await page.waitForTimeout(1500);
    ok("my productions: grid, search, open, hide and bring back",
      tiles0 >= 2 && found === 1 && afterHide === 0 && (await page.locator(".prod-tile").count()) === tiles0,
      `tiles ${tiles0}, found ${found}, after hide ${afterHide}`);
    await page.goto(launch.replace(/launch.*/, "#/home"));
    await page.locator(".photo-video").waitFor({ timeout: 10000 }).catch(() => {});
    ok("home: one photo -> video card with an image-only picker",
      (await page.locator(".photo-video").getByText("תמונה אחת ← סרטון").count()) === 1
      && (await page.locator('.photo-video input[type="file"][accept="image/*"]').count()) === 1);
    await setEngine("auto");
    await page.evaluate(() => localStorage.setItem("advanced", "1"));
    await page.reload();
    await page.getByText("פרויקטי דמו").waitFor();
    await shot("01-home");

    // --- opening scene: 20 s, 16:9, 5 shots, object + lighting refs
    await page.getByRole("button", { name: "סצנת פתיחה — חפץ + תאורה" }).click();
    await page.getByText("נוספו שתי תמונות דמו").waitFor({ timeout: 30000 });
    // also upload a real image through the UI file input with an explicit role
    await page.getByLabel("סוג הקובץ").first().selectOption("lighting");
    await page.locator('.chat input[type="file"]').first().setInputFiles(path.join(INPUTS, "lighting_ref.jpg"));
    // a file dropped in the chat is routed by the producer to the matching agent
    await page.locator(".msg.producer").filter({ hasText: "מחלקת הרפרנסים" }).last().waitFor({ timeout: 30000 });
    ok("chat upload routed to the reference agent", true);
    await chat(page, "תכנן קליפ של 20 שניות ב־16:9 מתמונות הרפרנס שלי", "5 שוטים");
    const pid = await page.evaluate(() => localStorage.getItem("pid"));
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid}/board`);
    await page.locator(".shot").first().waitFor();
    ok("board shows 5 shot cards", (await page.locator(".shot").count()) === 5);
    await shot("02-board");
    const s3Before = await page.locator(".shot").nth(2).innerText();
    const othersBefore = await Promise.all([0, 1, 3, 4].map((i) => page.locator(".shot").nth(i).innerText()));

    await chat(page, "תשנה רק את שוט 3: זווית מלמטה, תאורת לילה", "רק את S03");
    await page.waitForTimeout(1500);
    const s3After = await page.locator(".shot").nth(2).innerText();
    const othersAfter = await Promise.all([0, 1, 3, 4].map((i) => page.locator(".shot").nth(i).innerText()));
    ok("shot 3 changed", s3After !== s3Before && s3After.includes("Low angle"));
    ok("shots 1,2,4,5 unchanged", JSON.stringify(othersBefore) === JSON.stringify(othersAfter));
    await shot("03-board-after-shot3");

    // --- restore the previous version through the Versions tab
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid}/versions`);
    const row = page.locator("tr").filter({ hasText: "S03" }).first();
    await row.waitFor();
    const v = parseInt(await row.locator("td").first().innerText(), 10);
    await page.locator("tr").filter({ has: page.locator(`td:first-child:text-is("${v - 1}")`) }).getByRole("button", { name: "שחזר" }).click();
    await page.getByText(`שוחזר לגרסה ${v - 1}`).waitFor();
    await shot("04-versions");

    // --- reopen: stop the server, start it again, the restored state is still there
    await stopServer(true);
    launch = await startServer();
    await page.goto(launch);
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid}/board`);
    await page.locator(".shot").nth(2).waitFor();
    const s3Reopened = await page.locator(".shot").nth(2).innerText();
    ok("after restore + restart shot 3 is back to the earlier version", !s3Reopened.includes("Low angle"));

    // --- exports
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid}/export`);
    for (const [label, ext] of [["CSV", ".csv"], ["JSON", ".json"], ["Markdown", ".md"], ["ZIP", ".zip"]]) {
      const link = page.locator("a").filter({ hasText: label }).first();
      const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 20000 }), link.click()]);
      const f = path.join(WORK, "dl-" + dl.suggestedFilename());
      await dl.saveAs(f);
      ok(`export ${label} downloaded`, fs.statSync(f).size > 50 && f.endsWith(ext), dl.suggestedFilename());
    }
    await shot("05-export");

    // --- song → finished clip through the UI (demo engine, default approval mode)
    await page.goto(`http://127.0.0.1:${PORT}/#/`);
    await page.getByRole("button", { name: "משיר לקליפ — אות בדיקה 24 ש׳" }).click();
    await page.getByText("נוסף אות בדיקה").waitFor({ timeout: 30000 });
    const pid2 = await page.evaluate(() => localStorage.getItem("pid"));
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid2}/production`);
    await page.getByRole("button", { name: "הפק סרט מוגמר" }).first().click();
    await page.locator('input[name="engine"]').first().waitFor();
    await page.locator("label").filter({ hasText: "נכסי דמו" }).locator("input").check();
    await page.getByRole("button", { name: "התחל הפקה" }).click();
    // the virtual studio shows the agents at work (a station and a name tag per agent), and switches to the time line
    // 3D when the browser has WebGL2, the flat drawing otherwise (or when the user picks it)
    await page.locator(".r3-rec, .r3-host, .room-svg").first().waitFor({ timeout: 30000 });
    // on "auto" the room switches to its recordings once the production is seen running (the next poll)
    if (!(await page.locator(".room-svg").count())) await page.locator(".r3-rec").waitFor({ timeout: 20000 }).catch(() => {});
    if (!(await page.locator(".room-svg").count())) ok("3D room switched to its recordings while the production runs", (await page.locator(".r3-rec").count()) === 1);
    if (await page.locator(".r3-rec").count()) {
      // while a production runs the room plays its recordings (the graphics card is the production's): no 3D is built
      const src = await page.locator(".r3-rec video source").first().getAttribute("src");
      ok("3D room plays a recording during the production, without drawing", /clips\/(plan|sound|render|edit|idle)\.mp4$/.test(src || "")
        && !(await page.locator(".r3-host").isVisible()), src); // a room built before is hidden and paused
      const playing = await page.locator(".r3-rec video").evaluate((v) => new Promise((r) => {
        if (v.readyState >= 2) return r(v.videoWidth + " " + v.currentSrc.split("/").pop());
        v.addEventListener("loadeddata", () => r(v.videoWidth + " " + v.currentSrc.split("/").pop())); setTimeout(() => r(""), 15000); }));
      ok("the recording loads (a real video)", parseInt(playing) > 0, playing);
      // the user can always ask for the live room
      await page.locator(".r3-mode").selectOption("live");
      await page.locator(".r3-host canvas").waitFor({ timeout: 60000 });
    }
    if (await page.locator(".r3-host").count()) {
      await page.locator(".r3-loading").waitFor({ state: "detached", timeout: 120000 });
      ok("3D studio loaded (canvas, no fallback)", (await page.locator(".r3-host canvas").count()) >= 1);
      // the room's demo is offered only when no real production is live (it would hide the real work)
      ok("3D demo button hidden while a real production runs", (await page.locator(".r3-demo").count()) === 0);
      await page.locator(".r3-mode").selectOption("auto");
      await page.getByRole("button", { name: "✏️ תצוגה שטוחה" }).click();
      await page.locator(".room-svg").waitFor();
    }
    ok("virtual studio drawn with every agent's name tag", (await page.locator(".room .rm-tag").count()) >= 13);
    await page.getByRole("button", { name: "🧭 ציר זמן" }).click();
    await page.locator(".atl").first().waitFor();
    await page.getByRole("button", { name: "🏢 אולפן" }).click();
    await page.locator(".room-svg").waitFor();
    const t0 = Date.now();
    let approvals = 0;
    let delivered = false;
    while (Date.now() - t0 < 420000) {
      const btn = page.locator(".panel").filter({ hasText: "נדרש אישור" }).getByRole("button", { name: /^אשר/ }).first();
      if (await btn.isVisible().catch(() => false)) {
        if (approvals === 0) await shot("06-approval");
        await btn.click();
        approvals++;
        await page.waitForTimeout(1200);
        continue;
      }
      if (await page.getByRole("button", { name: "פתח ב־Finder" }).isVisible().catch(() => false)) { delivered = true; break; }
      if (await page.getByText("ההפקה נעצרה").isVisible().catch(() => false)) break;
      await page.waitForTimeout(1500);
    }
    ok("song→clip delivered through the UI", delivered, `${approvals} approvals clicked`);
    await page.locator("video").first().scrollIntoViewIfNeeded();
    await page.waitForTimeout(1500);
    await shot("07-delivery");
    const src = await page.locator("video").first().getAttribute("src");
    const resp = await page.request.get(new URL(src, `http://127.0.0.1:${PORT}/`).toString());
    const film = path.join(WORK, "ui-film.mp4");
    fs.writeFileSync(film, await resp.body());
    const pr = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-print_format", "json", "-show_streams", "-show_format", film]).toString());
    const kinds = pr.streams.map((s) => s.codec_type).sort().join(",");
    ok("delivered MP4 has video + audio", kinds === "audio,video", `${kinds}, ${(+pr.format.duration).toFixed(2)} s`);
    const playable = await page.locator("video").first().evaluate((v) => new Promise((res) => {
      if (v.readyState >= 1) return res(v.duration);
      v.addEventListener("loadedmetadata", () => res(v.duration));
      v.addEventListener("error", () => res(-1));
      setTimeout(() => res(-2), 8000);
    }));
    ok("browser <video> loads the film", playable > 20, `duration ${playable}`);

    // --- "not up to date": rewriting a shot's prompt after its take was made flags the card and the edit tab
    const doc2 = await page.evaluate((p) => fetch(`/api/projects/${p}`).then((r) => r.json()), pid2);
    const s1 = doc2.shots.find((s) => s.selected_take && !s.locked);
    const st = await page.evaluate(([p, s]) => fetch(`/api/projects/${p}/shots/${s}/prompt`, { method: "POST",
      headers: { "Content-Type": "application/json" }, body: "{}" }).then((r) => r.status), [pid2, s1 && s1.id]);
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid2}/board`);
    const badge = page.locator(`[data-stale="${s1 && s1.id}"]`);
    await badge.waitFor({ timeout: 15000 }).catch(() => {});
    ok("changed prompt → card shows ⚠️ לא מעודכן", st === 200 && (await badge.count()) === 1, `prompt ${st}`);
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid2}/edit`);
    await page.locator(".stale-note").waitFor({ timeout: 15000 }).catch(() => {});
    ok("edit tab lists the out-of-date shot", (await page.locator(".stale-note").textContent().catch(() => "")).includes("הפרומפט עודכן"));

    // --- music map and editor are editable in the UI
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid2}/music`);
    await page.locator("canvas.wave").waitFor();
    await shot("08-music");
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid2}/edit`);
    await page.locator(".tl .clip").first().waitFor();
    ok("timeline has clips", (await page.locator(".tl .clip").count()) >= 6);
    await shot("09-edit");

    // --- many videos → best moments → clip, all through the UI
    const MV = path.join(WORK, "mvids");
    fs.mkdirSync(MV, { recursive: true });
    const gen = {
      "a_sharp.mp4": ["-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=7"],
      "b_blurry.mp4": ["-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=7", "-vf", "boxblur=10:2"],
      "c_mandel.mp4": ["-f", "lavfi", "-i", "mandelbrot=s=640x360:r=25", "-t", "7"],
      "d_frozen.mp4": ["-f", "lavfi", "-i", "color=c=0x446688:s=640x360:r=25:d=6"],
      "e_life.mp4": ["-f", "lavfi", "-i", "life=s=640x360:mold=10:r=25:ratio=0.1:death_color=#C83232:life_color=#00ff00,scale=640:360", "-t", "7"],
    };
    for (const [n, a] of Object.entries(gen)) {
      execFileSync("ffmpeg", ["-y", "-v", "error", ...a, "-pix_fmt", "yuv420p", "-c:v", "libx264", path.join(MV, n)]);
    }
    await page.goto(`http://127.0.0.1:${PORT}/#/home`);
    await page.getByLabel("שם פרויקט חדש").fill("47 סרטונים (בדיקה עם 5)");
    await page.getByRole("button", { name: "צור", exact: true }).click();
    await page.getByText("פרויקט נוצר").waitFor();
    const pid3 = await page.evaluate(() => localStorage.getItem("pid"));
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid3}/moments`);
    await page.getByText("עוד אין סרטונים").waitFor();
    await page.getByLabel("סוג הקובץ").first().selectOption("footage");
    await page.locator('input[type="file"]').first().setInputFiles(Object.keys(gen).map((n) => path.join(MV, n)));
    await page.getByRole("button", { name: "סרוק את כל הסרטונים" }).waitFor({ timeout: 60000 });
    await page.getByLabel("סוג הקובץ").first().selectOption("song");
    await page.locator('input[type="file"]').first().setInputFiles(path.join(INPUTS, "song.mp3"));
    await page.locator(".msg.producer").filter({ hasText: "עורך הסאונד" }).last().waitFor({ timeout: 30000 });
    await shot("14b-chat-routing");
    await page.getByRole("button", { name: "סרוק את כל הסרטונים" }).click();
    await page.getByText(/^2\. בחירה/).waitFor({ timeout: 180000 });
    await shot("15-moments-scanned");
    const cards = await page.locator(".cards .panel").count();
    ok("moment cards shown", cards >= 5, `${cards} cards`);
    await page.getByRole("button", { name: "בחר אוטומטית את הטובים" }).click();
    await page.waitForTimeout(1500);
    if (await page.getByRole("button", { name: "נתח את השיר" }).last().isVisible()) {
      await page.getByRole("button", { name: "נתח את השיר" }).last().click();
      for (let i = 0; i < 120 && (await page.getByRole("button", { name: /^בנה והפק קליפ/ }).isDisabled()); i++) await page.waitForTimeout(1000);
    }
    await page.getByPlaceholder("למשל: קיץ 2026").fill("בדיקת רגעים");
    await shot("16-moments-selected");
    await page.getByRole("button", { name: /^בנה והפק קליפ/ }).click();
    await page.waitForURL(/production/, { timeout: 30000 });
    const t1 = Date.now();
    let delivered3 = false;
    while (Date.now() - t1 < 300000) {
      const btn = page.locator(".panel").filter({ hasText: "נדרש אישור" }).getByRole("button", { name: /^אשר/ }).first();
      if (await btn.isVisible().catch(() => false)) { await btn.click(); await page.waitForTimeout(1200); continue; }
      if (await page.getByRole("button", { name: "פתח ב־Finder" }).isVisible().catch(() => false)) { delivered3 = true; break; }
      if (await page.getByText("ההפקה נעצרה").isVisible().catch(() => false)) break;
      await page.waitForTimeout(1500);
    }
    await shot("17-moments-delivery");
    ok("moments clip delivered through the UI", delivered3);
    const vsrc = await page.locator("video").first().getAttribute("src");
    const vf = path.join(WORK, "moments-film.mp4");
    fs.writeFileSync(vf, await (await page.request.get(new URL(vsrc, `http://127.0.0.1:${PORT}/`).toString())).body());
    execFileSync("ffmpeg", ["-y", "-v", "error", "-ss", "1.8", "-i", vf, "-frames:v", "1", path.join(SHOTS, "18-moments-title-frame.png")]);

    // --- talking-short tab renders, with transcription / captions as separate choices
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid3}/talking`);
    const talk = path.join(WORK, "talk.mp4");
    execFileSync("ffmpeg", ["-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=6", "-f", "lavfi",
      "-i", "aevalsrc='0.3*(between(t,0.2,2)+between(t,3.5,5.5))*sin(2*PI*220*t)':s=48000:d=6", "-shortest",
      "-pix_fmt", "yuv420p", "-c:a", "aac", talk]);
    {
      await page.locator("select").filter({ has: page.locator('option[value="footage"]') }).first().selectOption("footage");
      await page.locator('input[type="file"]').first().setInputFiles(talk);
      await page.waitForTimeout(6000);  // upload + probe, then the tab lists the video with sound
    }
    await page.waitForTimeout(2000);
    const tOk = await page.getByText("שורט מדבר — מסרטון").isVisible().catch(() => false);
    const capOk = await page.getByText("כתוביות צרובות").isVisible().catch(() => false);
    const engOk = await page.getByText("מנוע תמלול").first().isVisible().catch(() => false);
    await shot("19-talking-tab");
    ok("talking-short tab shows transcription/captions choices and engine status", tOk && capOk && engOk);

    // --- visual look: cards for characters/location/frames, camera diagrams, DEMO pictures, approve a frame
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid}/look`);
    await page.getByText("לוק ויזואלי — לראות את הסרט").waitFor();
    await page.getByRole("button", { name: "עדכן כרטיסים מהתוכנית" }).click();
    await page.locator('[data-look="frame"]').first().waitFor({ timeout: 20000 });
    const nFrames = await page.locator('[data-look="frame"]').count();
    const nDiag = await page.locator('[data-look="frame"] .cam-diagram').count();
    await page.getByLabel("מנוע תמונה").selectOption({ label: "דמו (מסומן DEMO, לא מודל)" });
    await page.getByRole("button", { name: /צור את כל התמונות החסרות/ }).click();
    const nCards = await page.locator("[data-look]").count();
    for (let i = 0; i < 60 && (await page.locator("[data-look] .look-img").count()) < nCards; i++) await page.waitForTimeout(1000);
    const nImgs = await page.locator("[data-look] .look-img").count();
    const demoBadge = await page.locator("[data-look] .b-demo").count();
    await page.locator('[data-look="frame"]').first().getByRole("button", { name: "אשר כתמונת פתיחה לשוט" }).click();
    await page.locator('[data-look="frame"]').first().getByText("אושר").first().waitFor({ timeout: 10000 });
    await shot("20-look-tab");
    await page.locator('[data-look="frame"]').first().scrollIntoViewIfNeeded();
    await shot("21-look-frames");
    ok("visual look tab: frame per shot with camera diagram, DEMO pictures for every card, frame approved",
      nFrames === 5 && nDiag === 5 && nImgs === nCards && demoBadge === nCards, `${nFrames} frames, ${nImgs}/${nCards} pictures`);
    // --- identical-characters engine: both options with license and size; adding one is explicit
    await page.locator('[data-builtin="image"]').getByRole("button", { name: "פרטים והוספה" }).click();
    await page.locator("[data-builtin-key]").first().waitFor({ timeout: 10000 });
    const nOpts = await page.locator("[data-builtin-key]").count();
    const comm = await page.locator('[data-builtin-key="qwen_edit_2511"]').getByText("מסחרי מותר", { exact: true }).count();
    const nonComm = await page.locator('[data-builtin-key="qwen_image_21_turbo"]').getByText("לא מסחרי", { exact: true }).count();
    await page.locator('[data-builtin-key="qwen_edit_2511"]').getByRole("button", { name: "הוסף לאולפן" }).click();
    await page.locator('[data-builtin-key="qwen_edit_2511"]').getByText("נוסף לאולפן").waitFor({ timeout: 15000 });
    await page.locator('[data-builtin="image"]').scrollIntoViewIfNeeded();
    // the second panel: the ready-made video engine (from the approved frame)
    await page.locator('[data-builtin="video"]').getByRole("button", { name: "פרטים והוספה" }).click();
    const wan = await page.locator('[data-builtin-key="wan22_i2v_a14b"]').getByText("Install-Video.command").count()
      + await page.locator('[data-builtin="video"]').getByText("Install-Video.command").count();
    ok("video engine panel: Wan 2.2 listed with its installer", wan > 0, `${wan}`);
    await page.locator('[data-builtin-key="wan22_animate"]').waitFor({ timeout: 10000 }).catch(() => {});
    const anim = await page.locator('[data-builtin-key="wan22_animate"]').getByText("סרטון תנועה").count();
    ok("video engine panel: Wan 2.2 Animate (motion from a video) listed", anim === 1, `${anim}`);
    await shot("22-look-identical-engine");
    ok("image engines: 3 options with license (2 identical-characters + Z-Image), added on click, honest status without ComfyUI",
      nOpts === 3 && comm === 1 && nonComm === 1, `${nOpts} options`);
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid}/board`);
    await page.waitForTimeout(800);
    ok("board cards show the camera diagram", (await page.locator(".shot .cam-diagram").count()) === 5);
    // --- grey blockout: a sketch per shot, a camera change in the panel, saved and written into the prompt
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid}/blockout`);
    await page.locator(".bo-canvas").waitFor();
    const segs = await page.locator(".bo-seg").count();
    await page.locator(".bo-side select").first().selectOption("Orbit");
    await page.getByRole("button", { name: "💾 שמור סקיצה" }).click();
    await page.locator(".bo-seg.on", { hasText: "✓" }).waitFor({ timeout: 10000 });
    const painted = await page.evaluate(() => {
      const c = document.querySelector(".bo-canvas");
      const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
      const seen = new Set();
      for (let i = 0; i < d.length; i += 4 * 97) seen.add(d[i] >> 4 << 8 | d[i + 1] >> 4 << 4 | d[i + 2] >> 4);
      return seen.size;
    });
    await page.getByRole("button", { name: "▶ נגן" }).click();
    await page.waitForTimeout(1200);
    await shot("23-blockout");
    const bo = await page.evaluate((p) => fetch(`/api/projects/${p}`).then((r) => r.json()), pid);
    ok("grey blockout: a drawn sketch per shot, camera saved into the shot",
      segs === 5 && painted > 6 && bo.shots[0].camera_move === "Orbit" && !!bo.shots[0].blockout, `${segs} shots, ${painted} colours`);

    // --- settings in groups: the sketch-guide panel sits under engines; the AI studio can open with the studio
    await page.goto(`http://127.0.0.1:${PORT}/#/settings`);
    await page.getByRole("button", { name: "🎬 מנועים" }).click();
    const guideOk = await page.getByText("סקיצה אפורה כמדריך ל־LTX").isVisible();
    await page.getByRole("button", { name: "⭐ כללי" }).click();
    const autoOk = await page.getByText("לפתוח את הסטודיו AI יחד עם האולפן").isVisible();
    const hidden = !(await page.getByText("ComfyUI ברקע — בלי חלון Terminal").isVisible().catch(() => false));
    ok("settings split into groups (guide panel under engines, AI studio autostart under general)", guideOk && autoOk && hidden);

    // --- system action needs approval: the Finder button asks first, and we decline
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid2}/production`);
    page.removeAllListeners("dialog");
    let asked = "";
    page.once("dialog", (d) => { asked = d.message(); d.dismiss(); });
    await page.getByRole("button", { name: "פתח ב־Finder" }).click();
    await page.waitForTimeout(800);
    ok("Finder action asks for confirmation first", asked.length > 0, asked.slice(0, 80));
    page.on("dialog", (d) => d.accept());

    for (const [route, name] of [["#/status", "10-status"], ["#/connections", "11-connections"], ["#/agents", "12-agents"], ["#/skills", "13-skills"], ["#/audit", "14-audit"]]) {
      await page.goto(`http://127.0.0.1:${PORT}/${route}`);
      await page.waitForTimeout(2500);
      await shot(name);
    }
    ok("no uncaught page errors", errors.length === 0, errors.join(" | ").slice(0, 300));
  } catch (e) {
    console.error(e);
    if (errors.length) console.error("page errors:", errors.join(" | ").slice(0, 1500));
    await shot("zz-failure").catch(() => {});
    results.push({ name: "exception", ok: false, detail: String(e).slice(0, 500) });
  } finally {
    fs.writeFileSync(path.join(WORK, "browser-report.json"), JSON.stringify(results, null, 2));
    await browser.close();
    await stopServer(false);
    process.exit(results.every((r) => r.ok) ? 0 : 1);
  }
})();
