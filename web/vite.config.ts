import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The built app is served by FastAPI under /app/ (see diagbase/api/spa.py).
export default defineConfig({
  base: "/app/",
  plugins: [react()],
  server: {
    // In dev, Vite serves the screens and forwards API calls to uvicorn.
    proxy: { "/api": "http://localhost:8000" },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
  },
});
