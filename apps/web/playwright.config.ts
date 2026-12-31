import { createRequire } from "node:module";
import path from "node:path";
import { defineConfig } from "@playwright/test";

// Own ports and an own database, so the tests never touch your projects or a running `make dev`.
const next = createRequire(import.meta.url).resolve("next/dist/bin/next");
const API = 8123;
const WEB = 3123;
const bin = process.platform === "win32" ? "Scripts/python.exe" : "bin/python";
const python = path.resolve("../api/.venv", bin);
const data = `./data/e2e/${process.env.E2E_RUN ?? (process.env.E2E_RUN = String(Date.now()))}`;

export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  expect: { timeout: 25_000 },
  workers: 3,
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  reporter: [["list"]],
  use: {
    baseURL: `http://localhost:${WEB}`,
    viewport: { width: 1440, height: 900 },
    screenshot: "only-on-failure",
    browserName: "chromium",
    launchOptions: { executablePath: process.env.BROWSER_PATH || undefined },
  },
  webServer: [
    {
      command: `"${python}" -m uvicorn factory.api:app --port ${API}`,
      cwd: "../api",
      url: `http://localhost:${API}/api/health`,
      env: {
        LLM_MODE: "mock",
        RESEARCH_ENABLED: "true",
        BROWSER_ENABLED: "false",
        MOCK_STATION_DELAY_MS: "80",
        DATABASE_URL: `sqlite:///${data}/factory.db`,
        ARTIFACT_DIR: `${data}/artifacts`,
        WEB_ORIGIN: `http://localhost:${WEB}`,
      },
    },
    {
      command: `node "${next}" build && node "${next}" start -p ${WEB}`,
      url: `http://localhost:${WEB}`,
      timeout: 180_000,
      env: { NEXT_DIST_DIR: ".next-e2e", NEXT_PUBLIC_API_BASE_URL: `http://localhost:${API}` },
    },
  ],
});
