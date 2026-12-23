import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test } from "vitest";

const SOURCE = join(process.cwd(), "src");

/** Opening or closing styles that move or resize a popup, and its text with it. */
const MOVES = /(?:data-(?:starting|ending)-style|(?<![\w-])starting):-?(?:scale|translate|rotate)/;
/** Toasts slide in on their own, away from what the user is reading. */
const ALLOWED = [join("shared", "ui", "toast.tsx")];

test("popups fade in without moving their content", () => {
  const files = readdirSync(SOURCE, { recursive: true, encoding: "utf8" }).filter(
    (file) => /\.tsx?$/.test(file) && !/\.test\.tsx?$/.test(file) && !ALLOWED.includes(file),
  );
  expect(files.length).toBeGreaterThan(100);
  expect(files.filter((file) => MOVES.test(readFileSync(join(SOURCE, file), "utf8")))).toEqual([]);
});
