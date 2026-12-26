import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { brotliDecompressSync, gunzipSync } from "node:zlib"

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { compressDir } from "./compressAssets"

const SCRIPT = "console.log('HARP')\n".repeat(100)

describe("compressDir", () => {
  let dir: string

  beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), "harp-web-"))
  })

  afterEach(() => {
    rmSync(dir, { recursive: true, force: true })
  })

  it("writes gzip and brotli siblings of the text files, nested ones included", () => {
    mkdirSync(join(dir, "assets"))
    writeFileSync(join(dir, "index.html"), SCRIPT)
    writeFileSync(join(dir, "assets", "index-12345678.js"), SCRIPT)

    compressDir(dir)

    for (const path of [join(dir, "index.html"), join(dir, "assets", "index-12345678.js")]) {
      expect(gunzipSync(readFileSync(`${path}.gz`)).toString()).toEqual(SCRIPT)
      expect(brotliDecompressSync(readFileSync(`${path}.br`)).toString()).toEqual(SCRIPT)
    }
  })

  it("leaves images alone", () => {
    writeFileSync(join(dir, "logo.png"), SCRIPT)

    compressDir(dir)

    expect(existsSync(join(dir, "logo.png.gz"))).toBe(false)
    expect(existsSync(join(dir, "logo.png.br"))).toBe(false)
  })

  it("writes no sibling bigger than its file", () => {
    writeFileSync(join(dir, "empty.js"), "1")

    compressDir(dir)

    expect(existsSync(join(dir, "empty.js.gz"))).toBe(false)
    expect(existsSync(join(dir, "empty.js.br"))).toBe(false)
  })

  it("ignores a missing directory", () => {
    const missing = join(dir, "nope")

    compressDir(missing)

    expect(existsSync(missing)).toBe(false)
  })
})
