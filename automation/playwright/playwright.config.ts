// Owned by AI QA Studio, not by generated code: the sandbox mounts a run's files at ./work and runs this config.
import { defineConfig } from "@playwright/test";

const capture = (name: string, fallback: string) => process.env[name] || fallback;

export default defineConfig({
  testDir: "./work/tests",
  // Written inside the container first (bind mounts on some hosts reject the copies traces make), then copied out.
  outputDir: "/tmp/pw-artifacts",
  timeout: Number(process.env.E2E_TEST_TIMEOUT_MS || 60_000),
  retries: 0,
  workers: 1,
  forbidOnly: true,
  reporter: [["json", { outputFile: "./work/results/report.json" }], ["line"]],
  use: {
    baseURL: process.env.E2E_BASE_URL,
    screenshot: capture("E2E_SCREENSHOT", "only-on-failure") as "on" | "off" | "only-on-failure",
    trace: capture("E2E_TRACE", "retain-on-failure") as "on" | "off" | "retain-on-failure",
    video: capture("E2E_VIDEO", "off") as "on" | "off" | "retain-on-failure",
    ignoreHTTPSErrors: process.env.E2E_IGNORE_HTTPS_ERRORS === "true",
  },
});
