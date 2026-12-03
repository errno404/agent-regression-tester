import { defineConfig } from "@playwright/test";

// Starts the real API with the rule-based agents (no model) and a throwaway database.
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  reporter: [["list"], ["html", { open: "never" }]],
  use: { baseURL: "http://127.0.0.1:8765", trace: "retain-on-failure",
    channel: process.env.CI ? undefined : "chrome" },
  webServer: {
    command: "rm -rf ../data/e2e.db* && cd .. && uv run art serve --port 8765",
    url: "http://127.0.0.1:8765/health",
    env: { ART_ENABLE_SCRIPTED: "1", ART_DB: "data/e2e.db", ART_MODEL: "" },
    reuseExistingServer: false,
  },
});
