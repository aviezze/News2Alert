import { defineConfig } from "@playwright/test";

/** Needs the app running in DEMO: docker compose --env-file demo.env up -d --build */
export default defineConfig({
  testDir: "e2e",
  timeout: 45_000,
  expect: { timeout: Number(process.env.PATIENCE ?? 5_000) }, // longer for a slow free host
  retries: process.env.CI ? 1 : 0,
  use: {
    baseURL: process.env.APP_URL ?? "http://localhost:3000",
    launchOptions: process.env.CHROME ? { executablePath: process.env.CHROME } : {},
    trace: "retain-on-failure",
  },
});
