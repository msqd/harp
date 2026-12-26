// @vitest-environment node
import { existsSync, globSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import { expect, test } from "vitest";

// Vitest fails on an obsolete snapshot inside a file, not on the file left behind by a deleted or renamed test.
test("every snapshot file belongs to a test file", () => {
  const orphans = globSync("src/**/__snapshots__/*.snap").filter(
    (snapshot) => !existsSync(join(dirname(dirname(snapshot)), basename(snapshot, ".snap"))),
  );

  expect(orphans).toEqual([]);
});
