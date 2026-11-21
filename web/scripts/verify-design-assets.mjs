/** Check the restored design against its source assets before publication. */
import { readFile, readdir } from "node:fs/promises";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import path from "node:path";
import postcss from "postcss";

const root = fileURLToPath(new URL("../", import.meta.url));
const manifest = JSON.parse(await readFile(path.join(root, "design-assets.json"), "utf8"));
const client = path.join(root, "dist/client");
const references = new Set();
const classes = new Set();
for (const name of await readdir(client, { recursive: true })) {
  if (!name.endsWith(".css")) continue;
  const stylesheet = postcss.parse(await readFile(path.join(client, name), "utf8"));
  stylesheet.walkRules(rule => {
    for (const match of rule.selector.matchAll(/\.([_a-zA-Z][\w-]*)/g)) classes.add(match[1]);
  });
  stylesheet.walkDecls(declaration => {
    for (const match of declaration.value.matchAll(/url\(\s*["']?([^\s"')]+)["']?\s*\)/g)) {
      references.add(match[1]);
    }
  });
}
for (const asset of manifest.assets) {
  for (const directory of [path.join(root, "public"), client]) {
    const target = path.resolve(directory, asset.path.replace(/^\//, ""));
    if (!target.startsWith(directory + path.sep)) throw new Error("Invalid design asset path.");
    const bytes = await readFile(target);
    const actual = createHash("sha256").update(bytes).digest("hex");
    if (actual !== asset.sha256) throw new Error(`Design asset changed: ${asset.path}`);
  }
  if (asset.stylesheetReference && !references.has(asset.path)) {
    throw new Error(`The built styles no longer reference ${asset.path}.`);
  }
}
for (const name of manifest.requiredCssClasses) {
  if (!classes.has(name)) {
    throw new Error(`A restored design stylesheet is missing: .${name}`);
  }
}
console.log(`Verified ${manifest.assets.length} original design assets and the restored design styles in the production build.`);
