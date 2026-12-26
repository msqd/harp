import { existsSync, readdirSync, readFileSync } from "node:fs";
import { basename, dirname, join, relative, resolve } from "node:path";
import type { Plugin, Rolldown } from "vite";

/** The licences of the bundled packages, as Vite lists them: an intermediate file, not part of the build. */
const PACKAGES = "licenses.json";
const FONT = /\.(eot|otf|ttf|woff2?)$/;
const LICENCE_FILE = /^(ofl|licen[cs]e|copying)/i;
/** Under MPL-2.0 (§3.2), which asks to say where its source is. */
const LYDIA = "@msqd/lydia";

interface Package {
  name: string;
  version: string;
  identifier?: string;
  text?: string;
}

function section(title: string, text: string) {
  return `\n## ${title}\n\n${text.trim()}\n`;
}

/** The licence in the folder of a file, if any. */
function licenceBeside(path: string) {
  const file = readdirSync(dirname(path)).find((name) => LICENCE_FILE.test(name));
  return file && readFileSync(join(dirname(path), file), "utf8");
}

/** The fonts of public/, which the build copies without listing them. */
function publicFonts(dir: string) {
  if (!existsSync(dir)) return [];
  return readdirSync(dir, { recursive: true, encoding: "utf8" })
    .filter((name) => FONT.test(name))
    .map((name) => join(dir, name));
}

/** The repository a package declares, as an address to open. */
function sourceOf(dir: string): string {
  const { repository } = JSON.parse(readFileSync(join(dir, "package.json"), "utf8"));
  return repository.url.replace(/^git\+/, "").replace(/\.git$/, "");
}

/**
 * Writes licenses.txt, the licences of the packages and of the fonts the build ships: the minifier drops the notices
 * the packages carry in their code. Fails the build for a package or a font without one.
 */
export function licenses(): Plugin {
  let root: string;
  let publicDir: string;

  return {
    name: "harp:licenses",
    apply: "build",
    // an inlined font would not be one of the files of the build, and would go unchecked
    config: () => ({
      build: {
        license: { fileName: PACKAGES },
        assetsInlineLimit: (path: string) => (FONT.test(path) ? false : undefined),
      },
    }),
    configResolved(config) {
      root = config.root;
      publicDir = config.publicDir;
    },
    generateBundle: {
      // after Vite has listed the packages
      order: "post",
      handler(_, bundle) {
        const packages: Package[] = JSON.parse(String((bundle[PACKAGES] as Rolldown.OutputAsset).source));
        delete bundle[PACKAGES];

        const bundled = Object.values(bundle).flatMap((file) =>
          file.type === "asset" && FONT.test(file.fileName) ? file.originalFileNames : [],
        );
        const copied = publicFonts(publicDir).map((path) => relative(root, path));
        const fonts = new Map<string, string[]>();
        for (const font of [...bundled, ...copied]) {
          const licence = licenceBeside(resolve(root, font));
          if (!licence) {
            this.error(
              `No licence for the font ${font}: put its licence text beside it, in OFL.txt or LICENSE, or drop the font.`,
            );
          }
          fonts.set(licence, [...(fonts.get(licence) ?? []), basename(font)]);
        }

        const sections = [
          ...packages.map(({ name, version, identifier, text }) => {
            if (!text) {
              this.error(
                `No licence text for ${name} ${version}: use a version that ships a LICENSE file, or another package.`,
              );
            }
            const source = name === LYDIA ? `Source: ${sourceOf(join(root, "node_modules", name))}\n\n` : "";
            return section(`${name} - ${version} (${identifier})`, source + text);
          }),
          ...[...fonts].map(([licence, names]) => section(`Fonts: ${names.sort().join(", ")}`, licence)),
        ];
        this.emitFile({ type: "asset", fileName: "licenses.txt", source: `# Licenses\n${sections.join("")}` });
      },
    },
  };
}
