import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { brotliCompressSync, constants, gzipSync } from "node:zlib";
import type { Plugin } from "vite";

/** Images and fonts are compressed already. */
const COMPRESSIBLE = /\.(css|html|ico|js|json|map|mjs|svg|txt|wasm|webmanifest|xml)$/;

/**
 * Writes a .gz and a .br sibling next to each text file of a directory, when smaller than the file: the dashboard
 * serves them to the clients that accept them.
 *
 * The same as in ../frontend, which goes away with the current dashboard.
 */
export function compressDir(dir: string) {
  if (!existsSync(dir)) return;

  for (const entry of readdirSync(dir, { recursive: true, encoding: "utf8" })) {
    const path = join(dir, entry);
    if (!COMPRESSIBLE.test(entry) || !statSync(path).isFile()) continue;

    const content = readFileSync(path);
    const siblings = {
      ".gz": gzipSync(content, { level: constants.Z_BEST_COMPRESSION }),
      ".br": brotliCompressSync(content, {
        params: { [constants.BROTLI_PARAM_QUALITY]: constants.BROTLI_MAX_QUALITY },
      }),
    };
    for (const [suffix, compressed] of Object.entries(siblings)) {
      if (compressed.length < content.length) writeFileSync(path + suffix, compressed);
    }
  }
}

export function compressAssets(dir: string): Plugin {
  return {
    name: "harp:compress-assets",
    apply: "build",
    // once every file is written, those copied from public/ included
    closeBundle() {
      compressDir(dir);
    },
  };
}
