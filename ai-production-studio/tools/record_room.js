// Makes the virtual studio's recordings (frontend/public/studio3d/clips/*.mp4): the room is driven frame by
// frame in a hidden browser (fixed time steps, so a slow machine makes the same film) and ffmpeg joins the frames
// into a loop whose end fades into its start. Run from the studio folder, with the studio's .venv and Playwright:
//   NODE_PATH=$(npm root -g) node tools/record_room.js [clip ...]
// The clips: what the robots do in each part of a production (the same choreography as the room's demo).
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const fs = require("fs"), path = require("path"), os = require("os");
const ROOT = path.join(__dirname, ".."), OUT = path.join(ROOT, "frontend", "public", "studio3d", "clips");
const FPS = Number(process.env.FPS || 24), W = Number(process.env.RW || 1440), H = Number(process.env.RH || 900);
const LEN = Number(process.env.LEN || 12), FADE = 1.2; // seconds of loop; the last FADE seconds blend into the start
const CLIPS = {
  idle: { idle: true, t0: 24 },   // nothing to do: coffee breaks
  plan: { t0: 3 },                // producer, pre-production, writers, director
  sound: { t0: 18 },              // sound at the console and the mic, the designer at the mood board
  render: { t0: 33 },             // the video operator at the Mac rack and the camera
  edit: { t0: 56 },               // quality check, editing, delivery
  party: { t0: 85 },              // the film is ready
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  const want = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(CLIPS);
  const DATA = fs.mkdtempSync(path.join(os.tmpdir(), "rec-data-")), PORT = Number(process.env.PORT || 8896);
  const srv = spawn(path.join(ROOT, ".venv", "bin", "python"), ["-m", "backend.app"], { cwd: ROOT, env: { ...process.env, STUDIO_DATA: DATA, STUDIO_PORT: String(PORT), STUDIO_NO_NOTIFY: "1" }, stdio: "ignore" });
  let launch; for (let i = 0; i < 150 && !launch; i++) { await sleep(200); if (fs.existsSync(DATA + "/.launch-url")) { await sleep(400); launch = fs.readFileSync(DATA + "/.launch-url", "utf8").trim(); } }
  const b = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
  const page = await (await b.newContext({ viewport: { width: W + 200, height: H + 400 } })).newPage();
  await page.goto(launch); await sleep(1500);
  await page.evaluate(() => { localStorage.clear(); localStorage.setItem("studio.room.hq", "1"); localStorage.setItem("studio.room.record", "1"); localStorage.setItem("studio.room.mode", "live"); });
  const pid = await page.evaluate(async () => (await (await fetch("/api/projects", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: "הקלטה" }) })).json()).id);
  fs.mkdirSync(OUT, { recursive: true });
  for (const name of want) {
    const c = CLIPS[name];
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), `rec-${name}-`));
    await page.goto(launch.replace(/launch.*/, `#/p/${pid}/production`)); await page.reload();
    try {
      await page.waitForFunction(() => window.__rec && document.querySelector(".r3-host canvas") && !document.querySelector(".r3-loading"), null, { timeout: 240000 });
    } catch (e) {
      await page.screenshot({ path: path.join(os.tmpdir(), `rec-${name}-stuck.png`) });
      throw new Error(`${name}: the room did not open (${await page.evaluate(() => [location.href, !!window.__rec, document.querySelectorAll(".r3-host canvas").length, !!document.querySelector(".r3-loading"), localStorage.getItem("studio.room.record")].join(" "))})`);
    }
    console.log(name, "room ready");
    await page.evaluate(([w, h]) => window.__rec.start(w, h), [W, H]);
    const feed = (t) => page.evaluate(([t, idle]) => window.__rec.update(idle ? { now: 0, items: [], lanes: [], progress: { state: "" } } : window.__rec.demo(t)), [t, !!c.idle]);
    // up to the start of the clip: the room lives (no frames), the data comes once a second
    for (let t = 0; t < c.t0; t++) { await feed(t); await page.evaluate((f) => window.__rec.sim(1, f), FPS); }
    const n = Math.round((LEN + FADE) * FPS);
    const t1 = Date.now();
    for (let i = 0; i < n; i++) {
      if (i % FPS === 0) await feed(c.t0 + i / FPS);
      const url = await page.evaluate((f) => window.__rec.frame(f, 0.92), FPS);
      fs.writeFileSync(path.join(dir, `f${String(i).padStart(4, "0")}.jpg`), Buffer.from(url.split(",")[1], "base64"));
      if (i === 4) console.log(name, "about", Math.round(((Date.now() - t1) / 5) * n / 60000), "minutes");
    }
    // a loop: the clip without its first FADE seconds, whose last FADE seconds fade into those first ones
    const mp4 = path.join(OUT, `${name}.mp4`);
    execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-framerate", String(FPS), "-i", path.join(dir, "f%04d.jpg"),
      "-filter_complex", `[0]split[a][b];[a]trim=start=${FADE},setpts=PTS-STARTPTS[main];[b]trim=end=${FADE},setpts=PTS-STARTPTS[head];[main][head]xfade=transition=fade:duration=${FADE}:offset=${LEN - FADE},format=yuv420p[v]`,
      "-map", "[v]", "-c:v", "libx264", "-preset", "slow", "-crf", "24", "-movflags", "+faststart", "-an", mp4]);
    execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-i", mp4, "-frames:v", "1", "-q:v", "4", path.join(OUT, `${name}.jpg`)]);
    // the same clip in WebM (VP9) for browsers without H.264 (the MP4 comes first: Macs decode it in hardware)
    execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-i", mp4, "-c:v", "libvpx-vp9", "-crf", "36", "-b:v", "0", "-row-mt", "1", "-an", path.join(OUT, `${name}.webm`)]);
    console.log(name, "done", (fs.statSync(mp4).size / 1e6).toFixed(1), "MB");
    fs.rmSync(dir, { recursive: true, force: true });
  }
  await b.close(); srv.kill(); fs.rmSync(DATA, { recursive: true, force: true });
})();
