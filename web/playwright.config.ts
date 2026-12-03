import { defineConfig } from "@playwright/test";

// Two real servers with rule-based agents and throwaway databases: a local operator
// instance, and a public instance configured like the hosted one.
// PUBLIC_URL=https://… runs the public journey against a deployed instance instead.
const deployed = process.env.PUBLIC_URL;

export default defineConfig({
  testDir: "e2e",
  workers: 1,
  reporter: [["list"], ["html", { open: "never" }]],
  use: { trace: "retain-on-failure", channel: process.env.CI ? undefined : "chrome" },
  projects: [
    { name: "local", testMatch: "journey.spec.ts", use: { baseURL: "http://127.0.0.1:8765" } },
    { name: "public", testMatch: "public.spec.ts", use: { baseURL: deployed ?? "http://127.0.0.1:8766" } },
  ],
  webServer: deployed ? [] : [
    {
      command: "rm -rf ../data/e2e.db* && cd .. && uv run art serve --port 8765",
      url: "http://127.0.0.1:8765/health",
      env: { ART_ENABLE_SCRIPTED: "1", ART_DB: "data/e2e.db", ART_MODEL: "" },
      reuseExistingServer: false,
    },
    {
      command: "rm -rf ../data/e2e-public.db* && cd .. && uv run art serve --port 8766",
      url: "http://127.0.0.1:8766/health",
      env: { ART_PUBLIC_SCRIPTED: "1", ART_SEED_DIR: "experiments/published",
        ART_DB: "data/e2e-public.db", ART_MODEL: "" },
      reuseExistingServer: false,
    },
  ],
});
