import type { Locator } from "@playwright/test";

/**
 * The contrast of what an element draws against what surrounds it, read on a screenshot: the most common colour is the
 * background, the one furthest from it the ink, the blend of the edges being in between.
 */
export async function contrastAsRendered(element: Locator) {
  const image = (await element.screenshot({ animations: "disabled" })).toString("base64");
  return element.page().evaluate(async (base64) => {
    const picture = new Image();
    picture.src = `data:image/png;base64,${base64}`;
    await picture.decode();
    const canvas = new OffscreenCanvas(picture.width, picture.height);
    const context = canvas.getContext("2d") as OffscreenCanvasRenderingContext2D;
    context.drawImage(picture, 0, 0);
    const { data } = context.getImageData(0, 0, picture.width, picture.height);

    const luminance = ([r, g, b]: number[]) => {
      const [R, G, B] = [r, g, b].map((v) =>
        v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4,
      );
      return 0.2126 * R + 0.7152 * G + 0.0722 * B;
    };
    const ratio = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);

    const counts = new Map<string, number>();
    for (let i = 0; i < data.length; i += 4) {
      const colour = data.slice(i, i + 3).join();
      counts.set(colour, (counts.get(colour) ?? 0) + 1);
    }
    const colours = [...counts].sort(([, a], [, b]) => b - a).map(([colour]) => colour.split(",").map(Number));
    const background = luminance(colours[0]);
    return Math.round(Math.max(...colours.map((colour) => ratio(luminance(colour), background))) * 100) / 100;
  }, image);
}
