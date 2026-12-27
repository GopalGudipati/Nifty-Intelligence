import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// Flask owns these paths; everything else is a React route.
const backend = process.env.VITE_BACKEND_URL ?? "http://127.0.0.1:5000";
const flaskPaths = ["/api", "/oauth", "/share"];

const proxy = Object.fromEntries(flaskPaths.map((p) => [`^${p}/`, { target: backend }]));

/** Lists the built scripts and styles so public/sw.js can save them for offline use. */
const offlineAssets: Plugin = {
  name: "offline-assets",
  generateBundle(_, bundle) {
    const files = Object.keys(bundle).filter((f) => /\.(js|css)$/.test(f)).map((f) => `/${f}`);
    this.emitFile({ type: "asset", fileName: "offline-assets.json", source: JSON.stringify(files) });
  },
};

export default defineConfig({
  plugins: [react(), tailwindcss(), offlineAssets],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: { port: 5173, proxy },
  preview: { port: 4173, proxy },
});
