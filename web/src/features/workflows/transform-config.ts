type Config = Record<string, unknown>;
const source = { node_key: "", port: "out", path: [] };
const project = { source, path: [], target: "value", keep: true };
const pair = { a_key: ["id"], b_key: ["id"], a_path: ["items"], b_path: ["items"] };
export const initialSchema = {
  type: "object",
  properties: { value: { type: "string" } },
  required: ["value"],
  additionalProperties: false,
};
export const initialAssignment = { action: "copy", path: [], target: "" };
export const initialSort = { path: [], kind: "number", descending: false, nulls_first: false };
export const initialMetric = { operation: "count", path: [], target: "count" };

const initialSettings = {
  edit_fields: { source, keep: true, fields: [initialAssignment] },
  date_time: { ...project, timezone: "", destination: "UTC", seconds: 0, format: "" },
  split_out: project,
  aggregate: { source, path: [], target: "rows" },
  sort: { source, keys: [initialSort] },
  limit: { source, limit: 10, last: false },
  remove_duplicates: { source, keys: [["id"]], last: false, persistent: false },
  summarize: { source, groups: [], metrics: [initialMetric] },
  merge: { ...pair, join: "append", duplicates: "error" },
  compare_datasets: { ...pair, fields: [] },
  code: {
    source,
    mode: "item",
    code: "import json\nprint(json.dumps(data))",
    output_schema: { type: "object" },
  },
  html: { ...project, selector: "", attribute: "", many: false },
  markdown: { ...project, reverse: false },
  xml: { ...project, reverse: false },
} satisfies Record<string, Config>;
export const TRANSFORM_DEFAULTS: Record<keyof typeof initialSettings, Record<string, unknown>> &
  Record<string, Config> = initialSettings;

export function record(value: unknown): Config {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Config) : {};
}
export function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}
const hasPath = (raw: unknown) => list(raw).length > 0;
const sourceValid = (raw: unknown) => Boolean(record(raw).node_key && hasPath(record(raw).path));
const validName = (value: unknown) => typeof value === "string" && value !== "";

export function schemaPaths(raw: unknown, prefix = "structured"): string[] {
  const schema = record(raw);
  const paths = [prefix];
  if (schema.items) paths.push(...schemaPaths(schema.items, prefix + ".0"));
  for (const [key, child] of Object.entries(record(schema.properties))) {
    paths.push(...schemaPaths(child, prefix + "." + key));
  }
  return paths;
}

export function structuredPaths(settings: Config) {
  if (!settings.structured) return [];
  const config = record(settings.structured);
  return config.mode === "item"
    ? ["items", "structured", ...schemaPaths(config.output_schema, "structured.0")]
    : ["items", ...schemaPaths(config.output_schema)];
}

export function draftSchema(value: unknown): Config {
  if (Array.isArray(value))
    return { type: "array", items: value.length ? draftSchema(value[0]) : { type: "string" } };
  if (value === null) return { type: "null" };
  if (typeof value !== "object") return { type: typeof value };
  const properties = Object.fromEntries(
    Object.entries(value).map(([name, child]) => [name, draftSchema(child)]),
  );
  return {
    type: "object",
    properties,
    required: Object.keys(properties),
    additionalProperties: false,
  };
}

const types = ["string", "number", "integer", "boolean", "object", "array", "null"];
function schemaType(schema: Config) {
  if (!Array.isArray(schema.type)) return String(schema.type);
  return schema.type.length === 2 && schema.type.includes("null")
    ? String(schema.type.find((x) => x !== "null"))
    : "";
}
function segment(key: string) {
  return "/" + key.replaceAll("~", "~0").replaceAll("/", "~1");
}

function invalidKeyword(schema: Config): string | null {
  for (const name of ["minimum", "maximum"]) {
    if (name in schema && !Number.isFinite(schema[name])) return name;
  }
  if ("description" in schema && typeof schema.description !== "string") return "description";
  if ("properties" in schema && record(schema.properties) !== schema.properties)
    return "properties";
  const required = list(schema.required);
  if (required.some((k) => typeof k !== "string") || new Set(required).size !== required.length)
    return "required";
  return null;
}

export function schemaProblem(raw: unknown, path = ""): string | null {
  const schema = record(raw);
  const type = schemaType(schema);
  if (!types.includes(type) || (!path && schema.type !== "object")) return path + "/type";
  const allowed = ["type", "enum", "description"];
  if (type === "object") allowed.push("properties", "required", "additionalProperties");
  if (type === "array") allowed.push("items");
  if (type === "number" || type === "integer") allowed.push("minimum", "maximum");
  const bad = Object.keys(schema).find((k) => !allowed.includes(k));
  if (bad !== undefined) return path + segment(bad);
  const invalid = invalidKeyword(schema);
  if (invalid) return path + segment(invalid);
  if (type === "array") return schemaProblem(schema.items, path + "/items");
  if ("additionalProperties" in schema && typeof schema.additionalProperties !== "boolean")
    return path + "/additionalProperties";
  if ("enum" in schema && !list(schema.enum).length) return path + "/enum";
  const properties = record(schema.properties);
  if (
    "required" in schema &&
    (!Array.isArray(schema.required) || schema.required.some((k) => !Object.hasOwn(properties, k)))
  )
    return path + "/required";
  for (const [key, child] of Object.entries(properties)) {
    const issue = schemaProblem(child, path + "/properties" + segment(key));
    if (issue) return issue;
  }
  return null;
}

export function sampleProblem(raw: unknown, value: unknown, path = ""): string | null {
  const schema = record(raw);
  const here = path || "/";
  const type = schemaType(schema);
  if (
    list(schema.enum).length &&
    !list(schema.enum).some((v) => JSON.stringify(v) === JSON.stringify(value))
  )
    return here;
  if (Array.isArray(schema.type) && schema.type.includes("null") && value === null) return null;
  if (type === "array")
    return Array.isArray(value)
      ? (value
          .map((child, i) => sampleProblem(schema.items, child, path + "/" + i))
          .find(Boolean) ?? null)
      : here;
  if (type === "object") {
    if (!value || typeof value !== "object" || Array.isArray(value)) return here;
    const properties = record(schema.properties);
    for (const k of list(schema.required))
      if (!Object.hasOwn(value, String(k))) return path + segment(String(k));
    for (const [key, child] of Object.entries(value)) {
      if (!Object.hasOwn(properties, key)) {
        if (schema.additionalProperties === false) return path + segment(key);
        continue;
      }
      const issue = sampleProblem(properties[key], child, path + segment(key));
      if (issue) return issue;
    }
    return null;
  }
  if (typeof value === "number" && !Number.isFinite(value)) return here;
  if (type === "integer" && !Number.isInteger(value)) return here;
  if (
    typeof value === "number" &&
    (value < Number(schema.minimum) || value > Number(schema.maximum))
  )
    return here;
  if (type === "null") return value === null ? null : here;
  return typeof value === type || type === "integer" ? null : here;
}

/** Whether a Remove duplicates step keeps only what is above the value earlier runs got to. */
export function byMark(s: Config) {
  return Boolean(s.persistent) && (s.mode === "higher" || s.mode === "later");
}

function nestedProblems(kind: string, s: Config) {
  if (kind === "sort" && (!hasPath(s.keys) || list(s.keys).some((k) => !hasPath(record(k).path))))
    return ["keys"];
  if (kind === "remove_duplicates" && (!hasPath(s.keys) || list(s.keys).some((k) => !hasPath(k))))
    return ["keys"];
  if (kind === "summarize") {
    const metrics = list(s.metrics).map(record);
    if (
      !metrics.length ||
      metrics.some((m) => !m.target || (m.operation !== "count" && !hasPath(m.path)))
    )
      return ["metrics"];
  }
  if (kind === "edit_fields") {
    const fields = list(s.fields).map(record);
    if (
      !fields.length ||
      fields.some(
        (f) => (f.action !== "remove" && !f.target) || (f.action !== "set" && !hasPath(f.path)),
      )
    )
      return ["fields"];
  }
  return [];
}

export function transformProblems(kind: string, s: Config): Array<string | [string, string]> {
  if (kind === "agent" || kind === "llm") {
    const config = record(s.structured);
    if (!("structured" in s)) return [];
    if (
      schemaProblem(config.output_schema) ||
      ((config.source || config.mode === "item") && !sourceValid(config.source))
    )
      return [["structured", "unsupported_schema"]];
    return [];
  }
  const defaults = TRANSFORM_DEFAULTS[kind] ?? {};
  const found: Array<string | [string, string]> = nestedProblems(kind, s);
  if (defaults.source && !sourceValid(s.source)) found.push("source");
  if ("path" in defaults && kind !== "aggregate" && !hasPath(s.path)) found.push("path");
  for (const name of ["target", "code", "selector"])
    if (name in defaults && !validName(s[name])) found.push(name);
  if (kind === "limit" && (!Number.isInteger(s.limit) || Number(s.limit) < 0))
    found.push(["limit", "invalid_limit"]);
  if (kind === "remove_duplicates") {
    if (byMark(s) && list(s.keys).length > 1) found.push(["keys", "one_key"]);
    if ("mode" in s && !["seen", "higher", "later"].includes(String(s.mode))) found.push("mode");
  }
  if (kind === "code" && schemaProblem(s.output_schema)) found.push("output_schema");
  for (const field of ["a_path", "b_path", "a_key", "b_key"])
    if (field in defaults && field in s && !hasPath(s[field])) found.push(field);
  return found;
}
