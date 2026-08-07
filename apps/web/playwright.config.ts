import { defineConfig, devices } from "@playwright/test";

const webPort = 3100;
const apiPort = 8100;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 2 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://localhost:${webPort}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: [
    {
      command:
        "test ! -e /tmp/rag-scaffolding-e2e.db || unlink /tmp/rag-scaffolding-e2e.db; " +
        `uv run --package rag-scaffolding-api uvicorn rag_scaffolding.main:app --app-dir apps/api/src --host 127.0.0.1 --port ${apiPort}`,
      cwd: "../..",
      env: {
        RAG_ENV: "test",
        RAG_DATABASE_URL: "sqlite+aiosqlite:////tmp/rag-scaffolding-e2e.db",
        RAG_AUTO_CREATE_SCHEMA: "true",
        RAG_EAGER_TASKS: "true",
        RAG_SECRET_KEY: "playwright-secret-key-with-at-least-32-characters",
      },
      url: `http://127.0.0.1:${apiPort}/health/ready`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `npm run dev -- --port ${webPort}`,
      cwd: ".",
      env: {
        RAG_API_PROXY_TARGET: `http://127.0.0.1:${apiPort}`,
      },
      url: `http://localhost:${webPort}`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
