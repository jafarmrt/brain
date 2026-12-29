import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Built files are served by Django (WhiteNoise) under /static/web/.
// In development, `npm run dev` proxies the API and login to Django on :8000.
const django = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  base: "/static/web/",
  build: {
    outDir: "../backend/web/static/web",
    emptyOutDir: true,
    chunkSizeWarningLimit: 1200,
    rollupOptions: {
      output: {
        // The font keeps a fixed name so the Django login page can use it too.
        assetFileNames: (asset) => ((asset.name ?? "").endsWith(".woff2") ? "assets/vazirmatn[extname]" : "assets/[name]-[hash][extname]"),
      },
    },
  },
  server: {
    proxy: {
      "/api": django,
      "/accounts": django,
      "/admin": django,
    },
  },
});
