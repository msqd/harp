/**
 * The width `(min-width: …rem)` is answered for, jsdom having no media query; any other one does not match. A phone's by
 * default, so that a page draws beside its content only what a test asks for.
 */
export function atWidth(pixels: number) {
  // The tests in Node have no window.
  if (typeof window === "undefined") {
    return;
  }
  window.matchMedia = (media) => {
    const [, rem = "Infinity"] = media.match(/^\(min-width: (\d+)rem\)$/) ?? [];
    return Object.assign(new EventTarget(), { matches: pixels >= Number(rem) * 16, media }) as MediaQueryList;
  };
}
