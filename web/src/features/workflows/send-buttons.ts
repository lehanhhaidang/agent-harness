/** The buttons of a Send step: saved as rows, edited as one list. */

export type LinkButton = { text: string; url: string };
export type ButtonItem = LinkButton & { sameRow: boolean };

export function buttonList(rows: unknown): ButtonItem[] {
  if (!Array.isArray(rows)) return [];
  return rows.flatMap((row: LinkButton[]) =>
    (Array.isArray(row) ? row : []).map(({ text, url }, index) => ({
      text,
      url,
      sameRow: index > 0,
    })),
  );
}

export function buttonRows(items: ButtonItem[]): LinkButton[][] {
  const rows: LinkButton[][] = [];
  for (const { text, url, sameRow } of items) {
    const last = rows.at(-1);
    if (sameRow && last) last.push({ text, url });
    else rows.push([{ text, url }]);
  }
  return rows;
}
