import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  // Port 5173 + host "localhost" match the backend's default CORS_ORIGINS.
  server: { port: 5173, strictPort: true, host: "localhost" },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    // e2e/ holds the Playwright browser suite (npm run e2e), which needs a running backend.
    exclude: ["node_modules", "dist", "e2e"],
    css: false,
    // npm run test:coverage; every source file counts, also one that no test opens.
    coverage: { provider: "v8", reporter: ["text", "json-summary"], include: ["src/**/*.{ts,tsx}"], exclude: ["src/**/*.test.*", "src/test/**", "src/types/**"] },
    // Tests never touch a real backend: fetch is stubbed per test against this fake origin.
    env: { VITE_API_BASE_URL: "http://api.test/api/v1", VITE_API_TIMEOUT_MS: "2000" },
  },
});
