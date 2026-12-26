/// <reference types="vitest/config" />
import { resolve } from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { compressAssets } from "./vite-plugins/compressAssets.ts";
import { licenses } from "./vite-plugins/licenses.ts";

const outDir = resolve(import.meta.dirname, "../web_next");

export default defineConfig({
  // Where the dashboard serves the build.
  base: "/next/",
  plugins: [react(), tailwindcss(), licenses(), compressAssets(outDir)],
  // public/.gitkeep puts back the tracked placeholder the build empties the directory of.
  build: { outDir, emptyOutDir: true },
  test: {
    environment: "jsdom",
    include: ["{src,vite-plugins}/**/*.test.{ts,tsx}"],
    setupFiles: ["src/testing/setup.ts"],
  },
});
