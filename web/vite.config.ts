import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import { defineConfig, lazyPlugins } from "vite-plus";

const API = process.env.API_URL ?? "http://localhost:8000";
// Serve under a sub-path, e.g. BASE_PATH=/wispr-scaler-hackathon/ (default: the site root)
const BASE = process.env.BASE_PATH ?? "/";

// https://vite.dev/config/
export default defineConfig({
  base: BASE,
  fmt: { ignorePatterns: ["src/lib/api.gen.ts", "src/lib/openapi.json"] },
  lint: {
    plugins: ["react", "typescript", "oxc"],
    ignorePatterns: ["src/lib/api.gen.ts"],
    rules: {
      "react/rules-of-hooks": "error",
      "react/only-export-components": ["warn", { allowConstantExport: true }],
      "vite-plus/prefer-vite-plus-imports": "error",
    },
    options: { typeAware: true, typeCheck: true },
    jsPlugins: [{ name: "vite-plus", specifier: "vite-plus/oxlint-plugin" }],
  },
  server: {
    proxy: {
      "/api": API,
      "/clips": API,
      "/ws": { target: API.replace(/^http/, "ws"), ws: true },
    },
  },
  plugins: lazyPlugins(() => [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["favicon.svg", "apple-touch-icon.png"],
      manifest: {
        name: "boliboli",
        short_name: "boliboli",
        description: "Say what you need out loud, and skip calling ten local shops yourself.",
        theme_color: "#FFFFFF",
        background_color: "#FFFFFF",
        display: "standalone",
        icons: [
          { src: "icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
        ],
      },
      workbox: {
        navigateFallbackDenylist: [/\/api\//, /\/ws\//, /\/clips\//],
        runtimeCaching: [
          {
            urlPattern: ({ url }) => url.pathname.includes("/clips/"),
            handler: "CacheFirst",
            options: { cacheName: "clips", expiration: { maxEntries: 200 } },
          },
        ],
      },
    }),
  ]),
});
