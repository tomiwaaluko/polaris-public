import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { chromium } from "playwright";

// Serve only the local build. Replace the evidence response for one load.
const browser = await chromium.launch(process.env.CHROME ? { channel: "chrome" } : {});
const source = readFileSync("dist/data.js", "utf8");
const site = "https://atlas.invalid/";
try {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.setDefaultTimeout(4000);
  let response;
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    assert.equal(url.origin, new URL(site).origin);
    if (url.pathname === "/data.js") {
      return route.fulfill({ contentType: "text/javascript", body: response });
    }
    return route.fulfill({ path: "dist/" + (url.pathname.slice(1) || "index.html") });
  });

  for (const [hash, damaged, restored] of [
    ["home", "", ".plate"],
    ["sandbox", source + "lab.runs.naive.baseline.episodes.pop();", ".results"],
    ["traces", source + "pilot.rows.pop();", ".calls"],
    ["evidence", source + "delete pilot.arms.baseline.counts.task_success;", "table"],
  ]) {
    response = damaged;
    await page.goto(site + "index.html#" + hash);
    await page.reload();
    const failure = page.locator(".unavailable").first();
    assert.match(await failure.innerText(), /Evidence unavailable/i);
    assert.match(await failure.locator("a").first().getAttribute("href"), /f6b1afd.+\.json$/);
    assert.equal(await page.locator(restored).count(), 0);
    response = source;
    await failure.getByRole("button", { name: "Retry" }).click();
    await page.locator(restored).first().waitFor();
    console.log("PASS", hash, "unavailable and recovery");
  }
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
