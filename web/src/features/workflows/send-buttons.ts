/** The buttons of a Send or Reply step: saved as rows, edited as one list. */

/** A button opens an address or gives its value back to the bot. */
export type MessageButton = { text: string; url: string } | { text: string; value: string };
export type ButtonItem = MessageButton & { sameRow: boolean };

export function buttonList(rows: unknown): ButtonItem[] {
  if (!Array.isArray(rows)) return [];
  return rows.flatMap((row: MessageButton[]) =>
    (Array.isArray(row) ? row : []).map((button, index) => ({
      ...button,
      sameRow: index > 0,
    })),
  );
}

export function buttonRows(items: ButtonItem[]): MessageButton[][] {
  const rows: MessageButton[][] = [];
  for (const { sameRow, ...button } of items) {
    const last = rows.at(-1);
    if (sameRow && last) last.push(button);
    else rows.push([button]);
  }
  return rows;
}
