import assert from "node:assert/strict";
import { mkdirSync, readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { chromium } from "playwright";
import { PNG } from "pngjs";

const base = process.argv[2] || pathToFileURL("dist/index.html").href;
const output = "atlas-qa/" + (process.argv[3] || "local");
const handoff = "docs/frontend-design";
const routes = {
  home: "home",
  sandbox: "sandbox",
  traces: "traces",
  evidence: "evidence",
  architecture: "architecture",
  "home-alternate": "home/baseline",
  "sandbox-alternate": "sandbox/TCK-45649/reference",
  "traces-alternate": "traces/TCK-67842/baseline",
  "evidence-alternate": "evidence/regression",
};

function difference(left, right) {
  assert.equal(left.width, right.width);
  const delta = left.height - right.height;
  const sharedBytes = Math.min(left.data.length, right.data.length);
  let changed = 0;
  for (let i = 0; i < sharedBytes; i += 4) {
    if (left.data.readUInt32LE(i) !== right.data.readUInt32LE(i)) changed++;
  }
  return changed + " px" + (delta ? " (shared area, height delta " + delta + ")" : "");
}

mkdirSync(output, { recursive: true });
const browser = await chromium.launch(process.env.CHROME ? { channel: "chrome" } : {});
try {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", message => {
    if (message.type() === "error") errors.push(message.text());
  });
  for (const width of [1440, 390, 320, 768, 900, 1100]) {
    await page.setViewportSize({ width, height: width < 740 ? 844 : 900 });
    for (const [name, hash] of Object.entries(routes)) {
      const paired = width === 1440 || width === 390;
      if (!paired && name.includes("alternate")) continue;
      const filename = name + "-" + width + ".png";
      async function capture(url, path) {
        await page.goto(url + "#" + hash);
        await page.waitForFunction(route => location.hash === "#" + route &&
          document.querySelector("main h1"), hash);
        await page.evaluate(async () => {
          await new Promise(requestAnimationFrame);
          await document.fonts.ready;
        });
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width, filename);
        return PNG.sync.read(await page.screenshot({ fullPage: true, path }));
      }
      const prototype = await capture(pathToFileURL(handoff + "/prototype/index.html").href);
      const site = await capture(base, output + "/" + filename);
      const archive = paired ? PNG.sync.read(readFileSync(handoff + "/screens/" + filename)) : null;
      console.log(filename, "vs prototype:", difference(site, prototype),
        archive ? "vs handoff: " + difference(site, archive) : "");
    }
  }
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
