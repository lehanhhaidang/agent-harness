import type { Path } from "@/shared/api";

export const BINDING_MIME = "application/x-workflow-binding";

export type Dropped = {
  node_key: string;
  port: string;
  path: Path;
  kind: string;
  linked?: boolean;
  rowIndex?: number;
};

/** Backslash escapes dots and numeric object keys. Plain digits address array positions. */
export function parsePath(text: string): Path {
  if (!text) return [];
  const path: Path = [];
  let key = "";
  let escaped = false;
  for (let i = 0; i <= text.length; i++) {
    const char = text[i];
    if (char === undefined || char === ".") {
      path.push(!escaped && /^\d+$/.test(key) ? Number(key) : key);
      key = "";
      escaped = false;
    } else if (char === "\\" && i + 1 < text.length) {
      escaped = true;
      key += text[++i];
    } else key += char;
  }
  return path;
}

/** The text `parsePath` reads back as the same path. */
export function displayPath(path: unknown): string {
  if (!Array.isArray(path)) return "";
  return path
    .map((key) => {
      if (typeof key === "number") return String(key);
      const text = String(key);
      return /^\d+$/.test(text) ? "\\" + text : text.replace(/[.\\]/g, "\\$&");
    })
    .join(".");
}

/** The field dragged out of a payload, or null when the drop is anything else. */
export function droppedPath(raw: string): Dropped | null {
  try {
    const data = JSON.parse(raw);
    if (
      typeof data?.node_key === "string" &&
      typeof data.port === "string" &&
      Array.isArray(data.path) &&
      data.path.every((k: unknown) => typeof k === "string" || Number.isSafeInteger(k))
    )
      return data as Dropped;
  } catch {
    return null;
  }
  return null;
}

/** The part of a dragged path inside one item, without the item's own wrapper. */
export function relativePath(data: Dropped): Path {
  const row =
    typeof data.rowIndex === "number" && typeof data.path[data.rowIndex] === "number"
      ? data.rowIndex
      : data.path.findIndex((k) => typeof k === "number");
  if (row < 0) return data.path;
  return data.path.slice(row + (data.linked && data.path[row + 1] === "json" ? 2 : 1));
}
