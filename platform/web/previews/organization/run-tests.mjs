import { spawn } from "node:child_process";
import { dirname, resolve } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const web = resolve(here, "../..");
const root = resolve(web, "../..");
const url = "http://127.0.0.1:18784/team.html";
const server = spawn(process.execPath, [
  resolve(root, "node_modules/vite/bin/vite.js"),
  "preview",
  "--config",
  "previews/organization/vite.config.ts",
  "--host",
  "127.0.0.1",
  "--port",
  "18784",
], { cwd: web, stdio: "ignore" });
const stopServer = () => {
  if (!server.killed) server.kill("SIGTERM");
};
process.on("exit", stopServer);

try {
  let ready = false;
  for (let attempt = 0; attempt < 100; attempt++) {
    try {
      if ((await fetch(url)).ok) {
        ready = true;
        break;
      }
    } catch {}
    await delay(100);
  }
  if (!ready) throw new Error("Organization preview server did not start");
  const tests = spawn(process.execPath, [
    "--test",
    resolve(root, "tests/platform/web/preview/team-designs.test.mjs"),
    resolve(root, "tests/platform/web/preview/team-member-directory.test.mjs"),
  ], { cwd: web, stdio: "inherit", env: { ...process.env, TEAM_PREVIEW_URL: url } });
  process.exitCode = await new Promise((resolve) => tests.on("exit", (code, signal) =>
    resolve(code ?? (signal ? 1 : 0))));
} catch (error) {
  console.error(error);
  process.exitCode = 1;
} finally {
  stopServer();
}
