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
    await p.click("#min");
    await p.waitForSelector("main", { state: "hidden" });
    await p.click("#task");
    await p.click("#max");
    await p.click("#max");
    await p.click("#start");
    await p.click('#popup [data-call="logs"]');
    await p.click("#close");
    await p.click("#add");
    await p.fill("[name=name]", "минер");
    await p.click("#modal form button:not([type=button])");
    await p.click("[data-op=pair]");
    await p.fill("[name=name]", "Телефон");
    await p.click("#modal form button:not([type=button])");
    await p.waitForSelector("#url");
    if (!(await p.locator("dialog img").evaluate((i) => i.naturalWidth > 0)))
      throw Error("QR failed");
    if (!(await p.inputValue("#url")).includes("/минер/"))
      throw Error("URL encoding");
    const link = new URL(await p.inputValue("#url"));
    const res = await fetch("http://127.0.0.1:19979" + link.pathname, {
      headers: {
        "User-Agent": "v2raytun/android",
        "X-HWID": "testphone123",
        "X-Device-Model": "Phone",
      },
    });
    if (
      res.status !== 200 ||
      res.headers.get("X-FreeNet-Status") !== "pending" ||
      !(await res.json())[0].remarks.includes("Дождитесь")
    )
      throw Error("pending status");
    await p.click("#waiting button", { timeout: 6000 });
    await p.waitForFunction(() =>
      document.querySelector("#waiting").textContent.includes("Подтверждено"),
    );
    await p.click("#close");
    await p.click("#logs");
    await p.click('[data-tab="sub"]');
    await p.waitForSelector('#logtable td:has-text("Телефон")');
    await p.fill("#term", "минер");
    await p.click("#logtable tbody tr:first-child");
    if (
      (await p.innerText("#logdetail")).includes(link.pathname.split("/").pop())
    )
      throw Error("secret in journal");
    await p.waitForSelector('#freeze:has-text("Продолжить")');
    await p.click('[data-tab="audit"]');
    await p.waitForSelector('#logtable td:has-text("Подтверждение")');
    await p.click("#close");
    if (process.env.FN_PREVIEW)
      await p.screenshot({ path: process.env.FN_PREVIEW, fullPage: true });
    cp.execFileSync(process.env.PYTHON || ".venv/bin/python", [
      "-c",
      `
import sqlite3,sys,time
with sqlite3.connect(sys.argv[1]) as db:
    for i in range(96):
        for zone,city in [('RU','Moscow'),('DE','Frankfurt'),('KZ','Almaty'),('local','')]:
            for kind in ['tcp','https']:
                db.execute("insert into checks values(?,?,?,?,?,?,?)",(int(time.time())-900*i,zone,kind,int(i!=30),'TCP' if kind=='tcp' else 'HTTP 200',35+i,city))
`,
      path.join(dir, "state.db"),
    ]);
    await p.click("#monitor");
    await p.waitForSelector("#network .timeline");
    await p.click("[data-series='1']");
    await p.selectOption("#duration", "7");
    await p.waitForSelector("#diagnosis:has-text('Телефон')");
    if (process.env.FN_NETWORK)
      await p.screenshot({ path: process.env.FN_NETWORK });
    await p.setViewportSize({ width: 360, height: 750 });
    if (
      await p.evaluate(
        () =>
          document.querySelector("dialog").scrollWidth >
          document.querySelector("dialog").clientWidth,
      )
    )
      throw Error("monitor overflow");
    await p.setViewportSize({ width: 1152, height: 800 });
    await p.click("#close");
    await p.click("[data-op=edit]");
    await p.fill("[name=alias]", "Друг");
    await p.click("[data-extra='50']");
    await p.click("[data-days='7']");
    if ((await p.inputValue("[name=quota]")) !== "253")
      throw Error("quota increment");
    await p.screenshot({ path: "/tmp/fn-settings.png" });
    await p.click("#modal form button:not([type=button])");
    await p.waitForSelector("#view h2:text('Друг')");
    await p.waitForSelector("#view fieldset b:text('253')");
    await p.click("[data-op=format]");
    if ((await p.inputValue("#modal select")) !== "json")
      throw Error("default format");
    await p.selectOption("#modal select", "base64");
    await p.click("#modal form button:not([type=button])");
    await p.waitForSelector("#view .paper code:text('base64')");
    await p.click("[data-op=export]");
    await p.waitForSelector("#value");
    if (new URL(await p.inputValue("#value")).pathname !== link.pathname)
      throw Error("URL mismatch");
    await p.click("#close");
    await p.click("#home");
    await p.click("#inbox");
    await p.waitForSelector("#modal p:text('Новых заявок нет')");
    await p.click("#close");
    await p.click("#view td button");
    await p.setViewportSize({ width: 360, height: 750 });
    if (await p.evaluate(() => document.body.scrollWidth > innerWidth))
      throw Error("mobile overflow");
    if (
      await p.evaluate(
        () =>
          document.querySelector("#view").scrollWidth >
          document.querySelector("#view").clientWidth,
      )
    )
      throw Error("article overflow");
    await p.screenshot({ path: "/tmp/mobile98.png" });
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
