import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
  },
  css: {
    modules: {
      // Nomes legíveis no DevTools durante o desenvolvimento.
      generateScopedName: "[name]__[local]__[hash:base64:5]",
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.js",
    css: { modules: { classNameStrategy: "non-scoped" } },
  },
});
