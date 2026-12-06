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
  page.on("pageerror", (e) => errors.push(String(e)));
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
    await page.getByText("פרויקטי דמו").waitFor();
    await shot("01-home");

    // --- opening scene: 20 s, 16:9, 5 shots, object + lighting refs
    await page.getByRole("button", { name: "סצנת פתיחה — חפץ + תאורה" }).click();
    await page.getByText("נוספו שתי תמונות דמו").waitFor({ timeout: 30000 });
    // also upload a real image through the UI file input with an explicit role
    await page.getByLabel("סוג הקובץ").first().selectOption("lighting");
    await page.locator('input[type="file"]').first().setInputFiles(path.join(INPUTS, "lighting_ref.jpg"));
    await page.getByText("הועלה: lighting_ref.jpg").waitFor({ timeout: 30000 });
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

    // --- music map and editor are editable in the UI
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid2}/music`);
    await page.locator("canvas.wave").waitFor();
    await shot("08-music");
    await page.goto(`http://127.0.0.1:${PORT}/#/p/${pid2}/edit`);
    await page.locator(".tl .clip").first().waitFor();
    ok("timeline has clips", (await page.locator(".tl .clip").count()) >= 6);
    await shot("09-edit");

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
    await shot("zz-failure").catch(() => {});
    results.push({ name: "exception", ok: false, detail: String(e).slice(0, 500) });
  } finally {
    fs.writeFileSync(path.join(WORK, "browser-report.json"), JSON.stringify(results, null, 2));
    await browser.close();
    await stopServer(false);
    process.exit(results.every((r) => r.ok) ? 0 : 1);
  }
})();
