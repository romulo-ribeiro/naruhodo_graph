import { resolve } from "node:path";
import { defineConfig } from "vite";

const BUILD_ID = Date.now().toString(36);

export default defineConfig({
  base: process.env.VITE_BASE_PATH || "/naruhodo_graph/",
  publicDir: "public",
  define: {
    __APP_BUILD_ID__: JSON.stringify(BUILD_ID),
  },
  build: {
    rollupOptions: {
      input: {
        main: resolve(__dirname, "index.html"),
        grafo: resolve(__dirname, "grafo.html"),
      },
    },
  },
  server: {
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
