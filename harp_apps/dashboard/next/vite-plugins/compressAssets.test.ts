// @vitest-environment node
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { brotliDecompressSync, gunzipSync } from "node:zlib";
import { afterEach, beforeEach, expect, test } from "vitest";
import { compressDir } from "./compressAssets";

const SCRIPT = "console.log('HARP')\n".repeat(100);

let dir: string;

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), "harp-web-"));
});

afterEach(() => {
  rmSync(dir, { recursive: true, force: true });
});

test("writes gzip and brotli siblings of the text files, nested ones included", () => {
  mkdirSync(join(dir, "assets"));
  const files = [join(dir, "index.html"), join(dir, "assets", "index-12345678.js")];
  for (const file of files) writeFileSync(file, SCRIPT);

  compressDir(dir);

  for (const file of files) {
    expect(gunzipSync(readFileSync(`${file}.gz`)).toString()).toEqual(SCRIPT);
    expect(brotliDecompressSync(readFileSync(`${file}.br`)).toString()).toEqual(SCRIPT);
  }
});

test.each([
  ["fonts and images, compressed already", "lato.woff2", SCRIPT],
  ["a file its sibling would not be smaller than", "tiny.js", "1"],
])("leaves alone %s", (_, name, content) => {
  writeFileSync(join(dir, name), content);

  compressDir(dir);

  expect(existsSync(join(dir, `${name}.gz`))).toBe(false);
  expect(existsSync(join(dir, `${name}.br`))).toBe(false);
});

test("ignores a missing directory", () => {
  compressDir(join(dir, "nope"));

  expect(existsSync(join(dir, "nope"))).toBe(false);
});
