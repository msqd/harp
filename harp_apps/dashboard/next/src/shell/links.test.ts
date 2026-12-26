import { expect, test } from "vitest";
import { documentationUrl } from "./links";

test.each([
  ["1.2.3", "1.2"],
  ["1.2.3rc1", "latest"],
  ["1.2.4.dev3", "latest"],
  ["0.9.0-12-gabcdef", "latest"],
  [undefined, "latest"],
])("the documentation of version %s is the %s one", (version, line) => {
  expect(documentationUrl(version)).toBe(
    `https://docs.harp-project.net/en/${line}/user/?utm_source=dashboard&utm_medium=help`,
  );
});
