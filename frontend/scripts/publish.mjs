/**
 * Vite builds `dist/`; the Cloudflare deploy that runs from Git publishes the
 * `frontend/` root instead, so mirror the build output there.
 *
 * `index.source.html` is the Vite entry; this writes the compiled
 * `dist/index.source.html` out as root `index.html`, so a build never reads the
 * page it just wrote.
 */
import { cpSync, copyFileSync, existsSync, readdirSync, renameSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const dist = `${root}dist`;

if (!existsSync(`${dist}/index.source.html`)) {
  throw new Error("dist/index.source.html is missing; run vite build first.");
}

const assets = `${root}assets`;
if (existsSync(assets)) rmSync(assets, { recursive: true, force: true });
cpSync(`${dist}/assets`, assets, { recursive: true });

for (const file of ["fonts", "atlas-logo.jpg", "favicon.svg", "privacy.html", "terms.html", "support.html", "atlas-logo-120.png"]) {
  if (existsSync(`${dist}/${file}`)) {
    cpSync(`${dist}/${file}`, `${root}${file}`, { recursive: true, force: true });
  }
}

// Vite names the page after its entry; both deploys expect `index.html`.
renameSync(`${dist}/index.source.html`, `${dist}/index.html`);
copyFileSync(`${dist}/index.html`, `${root}index.html`);

console.log(`Published ${readdirSync(assets).length} files to frontend/ root.`);
