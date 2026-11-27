import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The built app is served by the Python control center. During development,
// `npm run dev` proxies API calls to it (start it with `python -m things_sync serve`).
export default defineConfig({
  plugins: [react()],
  build: { outDir: "dist", emptyOutDir: true, sourcemap: false },
  server: {
    proxy: {
      "/api": { target: "http://127.0.0.1:8765", changeOrigin: true },
    },
  },
});
