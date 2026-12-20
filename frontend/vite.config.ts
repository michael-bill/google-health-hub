import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  base: "/app/",
  server: {
    host: "127.0.0.1",
    strictPort: true,
    proxy: {
      "^/healthz$": "http://127.0.0.1:8767",
    },
  },
});
