/// <reference types="vitest/config" />
import { resolve } from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { compressAssets } from "./vite-plugins/compressAssets.ts";

const outDir = resolve(import.meta.dirname, "../web_next");

export default defineConfig({
  // Where the dashboard serves the build.
  base: "/next/",
  plugins: [react(), tailwindcss(), compressAssets(outDir)],
  // public/.gitkeep puts back the tracked placeholder the build empties the directory of.
  // The licences of the bundled packages ship with them: the minifier drops the notices they carry in their code.
  build: { outDir, emptyOutDir: true, license: { fileName: "licenses.txt" } },
  test: {
    environment: "jsdom",
    include: ["{src,vite-plugins}/**/*.test.{ts,tsx}"],
    setupFiles: ["src/testing/setup.ts"],
  },
});
