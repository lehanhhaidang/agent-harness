import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test } from "vitest";

const SOURCE = join(process.cwd(), "src");

/** Ways to make a scroll area that skip the utilities in `globals.css` holding room for the scrollbar. */
const UNSAFE =
  /(?<![\w-])overflow-(?:auto|scroll|x-auto|y-scroll)(?![\w-])|\[overflow(?:-[xy])?:(?:auto|scroll)|overflow[XY]?:\s*["'](?:auto|scroll)/;

test("every scroll area uses overflow-x-scroll or overflow-y-auto", () => {
  const files = readdirSync(SOURCE, { recursive: true, encoding: "utf8" }).filter(
    (file) => /\.tsx?$/.test(file) && !/\.test\.tsx?$/.test(file),
  );
  expect(files.length).toBeGreaterThan(100);
  expect(files.filter((file) => UNSAFE.test(readFileSync(join(SOURCE, file), "utf8")))).toEqual([]);
});
