/** Apply all pending migrations to the local preview database only. */
import { mkdir, writeFile } from "node:fs/promises";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { configureToolEnvironment } from "./tool-environment.mjs";

const root = fileURLToPath(new URL("../", import.meta.url));
if (process.argv.length > 2) throw new Error("db:migrate accepts no arguments and only migrates local data.");
configureToolEnvironment(root);
const configPath = path.join(root, ".wrangler/local-migrations.json");
await mkdir(path.dirname(configPath), { recursive: true });
await writeFile(configPath, JSON.stringify({
  name: "midnight-theater-local",
  compatibility_date: "2026-05-15",
  d1_databases: [{
    binding: "DB",
    database_name: "site-creator-d1",
    database_id: "00000000-0000-4000-8000-000000000000",
    migrations_dir: "../drizzle",
  }],
}, null, 2) + "\n");
const result = spawnSync(process.execPath, [
  path.join(root, "node_modules/wrangler/bin/wrangler.js"),
  "d1", "migrations", "apply", "DB", "--local", "--config", configPath,
  "--persist-to", path.join(root, ".wrangler/state"),
], { cwd: root, env: { ...process.env, CI: "true" }, stdio: "inherit", windowsHide: true });
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
