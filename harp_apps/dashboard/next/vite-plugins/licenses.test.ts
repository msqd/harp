// @vitest-environment node
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { build, type Rolldown } from "vite";
import { afterEach, beforeEach, expect, test } from "vitest";
import { licenses } from "./licenses";

let root: string;

function write(path: string, content: string) {
  mkdirSync(dirname(join(root, path)), { recursive: true });
  writeFileSync(join(root, path), content);
}

function addPackage(name: string, files: Record<string, string>) {
  write(`node_modules/${name}/package.json`, JSON.stringify({ name, version: "1.0.0", license: "MIT" }));
  write(`node_modules/${name}/index.js`, `console.log("${name}");`);
  for (const [file, content] of Object.entries(files)) write(`node_modules/${name}/${file}`, content);
}

/** An application importing a package and using a font, both with their licence. */
beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), "harp-licenses-"));
  write("index.html", '<script type="module" src="/main.js"></script>');
  write("main.js", 'import "dependency"; import "./style.css";');
  write("style.css", '@font-face { font-family: F; src: url("./fonts/f.woff2"); }\nbody { font-family: F; }');
  write("fonts/f.woff2", "font");
  write("fonts/OFL.txt", "The licence of the font.\n");
  addPackage("dependency", { LICENSE: "The licence of the dependency.\n" });
});

afterEach(() => {
  rmSync(root, { recursive: true, force: true });
});

/** The files of the built application, by name. */
async function built(): Promise<Record<string, string>> {
  const { output } = (await build({
    root,
    configFile: false,
    logLevel: "silent",
    plugins: [licenses()],
    build: { write: false },
  })) as Rolldown.RolldownOutput;
  return Object.fromEntries(
    output.map((file) => [file.fileName, String(file.type === "asset" ? file.source : file.code)]),
  );
}

test("licenses.txt gives the licences of the bundled packages and of the fonts", async () => {
  const files = await built();

  expect(files["licenses.txt"]).toContain("## dependency - 1.0.0 (MIT)\n\nThe licence of the dependency.\n");
  expect(files["licenses.txt"]).toContain("## Fonts: f.woff2\n\nThe licence of the font.\n");
  expect(Object.keys(files).filter((name) => name.includes("licenses"))).toEqual(["licenses.txt"]);
});

test("a font without a licence beside it fails the build, saying what to do", async () => {
  rmSync(join(root, "fonts/OFL.txt"));

  await expect(built()).rejects.toThrow(
    "No licence for the font fonts/f.woff2: put its licence text beside it, in OFL.txt or LICENSE, or drop the font.",
  );
});

test("a font of public/, copied as it is, is held to the same", async () => {
  write("public/fonts/g.woff2", "font");

  await expect(built()).rejects.toThrow("No licence for the font public/fonts/g.woff2:");
});

test("a package without a licence text fails the build, saying what to do", async () => {
  write("main.js", 'import "dependency"; import "bare"; import "./style.css";');
  addPackage("bare", {});

  await expect(built()).rejects.toThrow(
    "No licence text for bare 1.0.0: use a version that ships a LICENSE file, or another package.",
  );
});

test("says where the source of lydia is, which its licence asks for", async () => {
  write("main.js", 'import "@msqd/lydia"; import "./style.css";');
  addPackage("@msqd/lydia", { LICENSE: "Mozilla Public License\n" });
  write(
    "node_modules/@msqd/lydia/package.json",
    JSON.stringify({
      name: "@msqd/lydia",
      version: "1.0.0",
      license: "MPL-2.0",
      repository: { type: "git", url: "git+https://example.com/lydia.git" },
    }),
  );

  const files = await built();

  expect(files["licenses.txt"]).toContain(
    "## @msqd/lydia - 1.0.0 (MPL-2.0)\n\nSource: https://example.com/lydia\n\nMozilla Public License\n",
  );
});
