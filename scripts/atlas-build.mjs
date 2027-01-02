import { copyFileSync, mkdirSync, readdirSync, rmSync } from "node:fs";

const root = new URL("../", import.meta.url);
const output = new URL("dist/", root);
const source = new URL("web/", root);

// Only ship the browser entry points, evidence, local typefaces and notices.
const assets = [
  "index.html", "north.svg", "style.css", "operations.css",
  "data.js", "shared.js", "atlas.js", "pages.js", "app.js",
  "LICENSE", "NOTICE",
];
for (const file of readdirSync(new URL("fonts/", source))) {
  if (file.endsWith(".woff2") || file.endsWith("-LICENSE.txt")) {
    assets.push("fonts/" + file);
  }
}

rmSync(output, { recursive: true, force: true });
mkdirSync(new URL("fonts/", output), { recursive: true });
for (const asset of assets) {
  copyFileSync(new URL(asset, source), new URL(asset, output));
}
console.log("Built dist/ with", assets.length, "static files.");
