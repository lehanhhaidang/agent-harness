import type { GraphNode } from "./graph";

type Settings = Record<string, unknown>;
/** Words a summary needs, already translated. */
export type SummaryWords = {
  daily: (time: string) => string;
  weekdays: (time: string) => string;
  webhook: string;
  sse: string;
  chat: string;
  form: string;
  manual: string;
  seconds: (count: number) => string;
  items: (count: number) => string;
  rounds: (count: number) => string;
  /** Names of table operations and join methods. */
  option: (value: string) => string;
};

const OPERATORS: Record<string, string> = {
  equals: "=",
  eq: "=",
  not_equals: "≠",
  ne: "≠",
  greater_than: ">",
  gt: ">",
  ge: "≥",
  less_than: "<",
  lt: "<",
  le: "≤",
};

function text(value: unknown): string {
  return typeof value === "string" || typeof value === "number" || typeof value === "boolean"
    ? String(value).replace(/\s+/g, " ").trim()
    : "";
}
function list(value: unknown): Settings[] {
  return Array.isArray(value) ? value.filter((v) => v && typeof v === "object") : [];
}
/** The last named part of a path: `["body", 0, "total"]` reads as `total`. */
function field(path: unknown): string {
  if (!Array.isArray(path)) return "";
  return text(path.filter((part) => typeof part === "string").at(-1));
}
function names(values: string[]): string {
  return values.filter(Boolean).join(", ");
}

function rule(item: Settings | undefined): string {
  if (!item) return "";
  const byPath = "path" in item;
  const left = byPath ? field(item.path) : text(item.left);
  if (!left) return "";
  const operator = text(item.operator);
  const right = text(byPath ? item.value : item.right);
  return [left, OPERATORS[operator] ?? operator.replaceAll("_", " "), right]
    .filter(Boolean)
    .join(" ");
}

/** `https://shop.vn/api/v1/orders?x=1` reads as `…/orders`; an address without a path as its host. */
function shortUrl(value: unknown): string {
  const url = text(value).replace(/^\w+:\/\//, "");
  const [host = "", ...parts] = (url.split(/[?#]/)[0] ?? "").split("/");
  const last = parts.filter(Boolean).at(-1);
  return last ? `…/${last}` : host;
}

function trigger(settings: Settings, words: SummaryWords): string {
  const cron = text((settings.schedule as Settings | undefined)?.cron);
  const [, minute, hour, days] = cron.match(/^(\d{1,2}) (\d{1,2}) \* \* (\*|1-5)$/) ?? [];
  if (minute && hour) {
    const time = `${hour.padStart(2, "0")}:${minute.padStart(2, "0")}`;
    return days === "*" ? words.daily(time) : words.weekdays(time);
  }
  if (cron) return cron;
  if (settings.webhook) return words.webhook;
  if (settings.sse) return shortUrl((settings.sse as Settings).url) || words.sse;
  if (settings.chat) return words.chat;
  return settings.form ? words.form : words.manual;
}

type Summarize = (settings: Settings, words: SummaryWords) => string;
const firstRule: Summarize = (s) => {
  const rules = list(s.rules);
  const first = rule(rules[0]);
  return first && rules.length > 1 ? `${first} +${rules.length - 1}` : first;
};
const message: Summarize = (s) => text(s.message);
const byField: Summarize = (s) => field(s.path);

const SUMMARIES: Partial<Record<GraphNode["type"], Summarize>> = {
  start: trigger,
  agent: message,
  llm: message,
  ask: message,
  send: message,
  reply: message,
  tool: (s) => text(s.tool),
  knowledge: (s) => text(s.query),
  condition: firstRule,
  filter: firstRule,
  switch: firstRule,
  for_each: (s) => text(s.list),
  loop: (s, words) => words.rounds(Number(s.max_rounds) || 0),
  template: (s) => text(s.text),
  end: (s) => names(list(s.outputs).map((output) => text(output.name))),
  http_request: (s) => (s.url ? `${text(s.method)} ${shortUrl(s.url)}` : ""),
  rss_feed_read: (s) => shortUrl(s.url),
  data_table: (s, words) => words.option(text(s.operation)),
  convert_to_file: (s) => text(s.filename),
  compression: (s) => text(s.filename),
  wait: (s, words) => text(s.until) || words.seconds(Number(s.seconds) || 0),
  respond_to_webhook: (s) => text(s.status),
  stop_error: (s) => text(s.message) || text(s.code),
  edit_fields: (s) => names(list(s.fields).map((item) => text(item.target) || field(item.path))),
  sort: (s) =>
    names(
      list(s.keys).map((key) => {
        const name = field(key.path);
        return name && `${name} ${key.descending ? "↓" : "↑"}`;
      }),
    ),
  limit: (s, words) => words.items(Number(s.limit) || 0),
  aggregate: (s) => text(s.target),
  summarize: (s) => names(list(s.metrics).map((metric) => text(metric.target))),
  remove_duplicates: (s) => names(Array.isArray(s.keys) ? s.keys.map(field) : []),
  merge: (s, words) => words.option(text(s.join)),
  split_out: byField,
  date_time: byField,
  html: (s) => text(s.selector) || field(s.path),
  markdown: byField,
  xml: byField,
  coingecko: (s) => text(s.coin_id) || text(s.coin_ids) || text(s.currency),
  quickchart: (s) => text(s.type),
  notion: (s) => text(s.title) || text(s.query),
  gmail: (s) => text(s.to) || text(s.subject) || text(s.query),
  google_sheets: (s) => text(s.sheet) || text(s.title),
  x: (s) => text(s.query) || text(s.text) || text(s.user),
};

/** One line under the card saying what this step is set up to do; empty until it is set up. */
export function summaryOf(node: GraphNode, words: SummaryWords): string {
  return SUMMARIES[node.type]?.(node.settings, words) ?? "";
}
