const { chromium } = require("playwright-core"),
  fs = require("fs"),
  os = require("os"),
  path = require("path"),
  cp = require("child_process");
(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "fn-smoke-"));
  const proc = cp.spawn(
    process.env.PYTHON || ".venv/bin/python",
    ["freenet.py"],
    {
      env: { ...process.env, FREENET_HOME: dir, FREENET_PORT: "19978" },
      stdio: "inherit",
    },
  );
  let browser;
  try {
    browser = await chromium.launch({
      executablePath: "/usr/bin/chromium",
      headless: true,
      args: ["--disable-background-networking"],
    });
    const p = await browser.newPage({ viewport: { width: 1152, height: 800 } });
    p.setDefaultTimeout(3500);
    p.on("pageerror", (err) => console.log(err.message));
    for (let i = 0; i < 60; i++) {
      if (proc.exitCode !== null) throw Error("Panel stopped");
      try {
        if ((await fetch("http://127.0.0.1:19978/")).ok) break;
      } catch {}
      await new Promise((r) => setTimeout(r, 100));
    }
    await p.goto("http://127.0.0.1:19978/");
    await p.fill(
      "#auth input",
      fs.readFileSync(path.join(dir, "admin.key"), "utf8").trim(),
    );
    await p.click("#auth button");
    await p.click("#add");
    await p.fill("[name=name]", "пилот");
    await p.click("#modal form button");
    await p.click("[data-op=device]");
    await p.fill("[name=name]", "Телефон");
    await p.click("#modal form button");
    await p.waitForSelector("[data-op=invite]");
    await p.screenshot({ path: "/tmp/freenet-preview.png" });
    await p.click("[data-op=invite]");
    await p.click("#modal form button");
    await p.waitForSelector("#url");
    if (!(await p.locator("dialog img").evaluate((i) => i.naturalWidth > 0)))
      throw Error("QR failed");
    const link = new URL(await p.inputValue("#url"));
    const res = await fetch("http://127.0.0.1:19979" + link.pathname, {
      headers: { "X-HWID": "testphone123", "X-Device-Model": "Phone" },
    });
    if (res.status !== 403) throw Error("pending status");
    await p.click("#waiting button", { timeout: 6000 });
    await p.waitForFunction(() =>
      document.querySelector("#waiting").textContent.includes("Подтверждено"),
    );
    await p.click("#close");
    if (process.env.FN_PREVIEW)
      await p.screenshot({ path: process.env.FN_PREVIEW, fullPage: true });
    await p.click("[data-op=export]");
    await p.waitForSelector("#value");
    if (new URL(await p.inputValue("#value")).pathname !== link.pathname)
      throw Error("URL mismatch");
    await p.click("#close");
    await p.setViewportSize({ width: 360, height: 750 });
    if (await p.evaluate(() => document.body.scrollWidth > innerWidth))
      throw Error("mobile overflow");
    console.log("UI OK");
  } finally {
    await browser?.close();
    proc.kill();
    fs.rmSync(dir, { recursive: true, force: true });
  }
})().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
