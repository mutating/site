import { randomBytes } from "node:crypto";
import { defineConfig } from "@playwright/test";

const baseURL = "http://127.0.0.1:18129";
process.env.INTRA_TEST_PASSWORD ??= randomBytes(24).toString("hex");
process.env.INTRA_TEST_SEED ??= randomBytes(20).toString("hex");

export default defineConfig({
  testDir: "../../tests/platform/intra",
  timeout: 45_000,
  workers: 1,
  projects: (["chromium", "firefox", "webkit"] as const).map(browserName => ({
    name: browserName,
    use: { browserName, locale: "ru-RU" },
  })),
  use: { baseURL, viewport: { width: 1440, height: 900 } },
  webServer: {
    command: "../api/.venv/bin/python ../../tests/platform/intra/serve.py",
    url: baseURL + "/health/ready",
    env: { PYTHONPATH: "." },
    timeout: 60_000,
    reuseExistingServer: false,
  },
});
