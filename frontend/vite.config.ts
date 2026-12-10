import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

/** The Vite entry is `index.source.html`; root `index.html` is published output. */
const devIndex = {
  name: "atlas-dev-index",
  configureServer(server: any) {
    server.middlewares.use((req: any, _res: any, next: () => void) => {
      if (req.url === "/" || req.url.startsWith("/?") || req.url === "/index.html") {
        req.url = "/index.source.html";
      }
      next();
    });
  },
};

export default defineConfig({
  plugins: [react(), devIndex],
  server: {
    port: 5173,
    host: true,
  },
  build: {
    outDir: "dist",
    sourcemap: false,
    modulePreload: {
      polyfill: true,
    },
    rollupOptions: {
      input: { index: "index.source.html" },
      output: {
        manualChunks(id) {
          const marker = id.lastIndexOf("node_modules/");
          if (marker === -1) return undefined;
          const parts = id.slice(marker + "node_modules/".length).split("/");
          const pkg = parts[0].startsWith("@") ? `${parts[0]}/${parts[1]}` : parts[0];
          if (["recharts", "victory-vendor", "react-smooth"].includes(pkg) || pkg.startsWith("d3-")) {
            return "vendor-charts";
          }
          if (pkg === "xlsx") return "vendor-excel";
          if (pkg === "@tanstack/react-query") return "vendor-query";
          if (pkg.startsWith("@supabase/")) return "vendor-supabase";
          if (pkg.startsWith("@remix-run/")) return "vendor-react";
          if (["react", "react-dom", "react-router", "react-router-dom", "scheduler"].includes(pkg)) {
            return "vendor-react";
          }
          return "vendor-misc";
        },
        chunkFileNames: "assets/[name]-[hash].js",
        entryFileNames: "assets/[name]-[hash].js",
        assetFileNames: "assets/[name]-[hash].[ext]",
      },
    },
    chunkSizeWarningLimit: 600,
  },
});
