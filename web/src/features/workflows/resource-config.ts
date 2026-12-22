const input = { node_key: "", port: "out", path: ["items"] };
const initialSettings = {
  http_request: {
    method: "GET",
    url: "",
    credential_id: null,
    response: "json",
    pages: 1,
    query: {},
    headers: {},
    body: null,
    graphql: false,
    partial_data: false,
    next_path: [],
    cursor_param: "",
    filename: "download.json",
  },
  rss_feed_read: { url: "", only_new: false },
  extract_from_file: { source: input, split: false, empty_as_null: false },
  convert_to_file: { source: input, format: "csv", columns: [], filename: "export.csv" },
  data_table: {
    source: input,
    operation: "upsert",
    table_id: "",
    schema_version: 1,
    where: {},
    offset: 0,
    limit: 10,
  },
  compression: { source: input, decompress: false, filename: "archive.zip" },
} satisfies Record<string, Record<string, unknown>>;
export const resourceDefaults: Record<keyof typeof initialSettings, Record<string, unknown>> &
  Record<string, Record<string, unknown>> = initialSettings;

export function resourceProblems(kind: string, s: Record<string, unknown>): string[] {
  const issues: string[] = [];
  const writesText = kind === "convert_to_file" && s.format === "md";
  const optional =
    writesText ||
    kind === "http_request" ||
    kind === "rss_feed_read" ||
    s.operation === "search" ||
    !!s.file_id;
  const source = s.source as { node_key?: string; path?: unknown[] } | undefined;
  if ((source || !optional) && (!source?.node_key || !source.path?.length)) issues.push("source");
  if ((kind === "http_request" || kind === "rss_feed_read") && !s.url) issues.push("url");
  if (kind === "data_table" && !s.table_id) issues.push("table_id");
  if (kind === "http_request" && s.credential_id === "") issues.push("credential_id");
  if (kind === "http_request" && Number(s.pages) < 1) issues.push("pages");
  if (kind === "convert_to_file" && !s.filename) issues.push("filename");
  if (writesText && !String(s.text ?? "").trim()) issues.push("text");
  return issues;
}
