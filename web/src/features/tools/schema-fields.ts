/**
 * The arguments of a tool as form fields, read from its JSON schema. Used to try a tool and to write
 * approval conditions.
 */
export type FieldKind = "string" | "number" | "integer" | "boolean" | "enum" | "list" | "json";

export type SchemaField = {
  /** Dotted path, as approval conditions name arguments (`body.amount`). */
  path: string;
  description: string;
  kind: FieldKind;
  required: boolean;
  options: string[];
};

type Schema = { [key: string]: unknown };

function isSchema(value: unknown): value is Schema {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const MAX_DEPTH = 3;

/** Follows a local `$ref` and steps into the one real branch of an optional value. */
function resolved(node: Schema, root: Schema): Schema {
  if (typeof node.$ref === "string" && node.$ref.startsWith("#/")) {
    let target: unknown = root;
    for (const part of node.$ref.slice(2).split("/")) {
      target = isSchema(target) ? target[part] : undefined;
    }
    if (isSchema(target)) return { ...target, ...node, $ref: undefined };
  }
  const branches = [node.anyOf, node.oneOf].find(Array.isArray)?.filter(isSchema) ?? [];
  const real = branches.filter((branch) => branch.type !== "null");
  return real.length === 1 && real[0] ? { ...node, ...resolved(real[0], root) } : node;
}

function typeOf(node: Schema): unknown {
  return Array.isArray(node.type) ? node.type.find((type) => type !== "null") : node.type;
}

function kindOf(node: Schema, root: Schema): FieldKind {
  if (Array.isArray(node.enum) && node.enum.every((option) => typeof option === "string")) {
    return "enum";
  }
  const type = typeOf(node);
  if (type === "string" || type === "number" || type === "integer" || type === "boolean") {
    return type;
  }
  const items = type === "array" && isSchema(node.items) ? resolved(node.items, root) : null;
  return items && typeOf(items) === "string" ? "list" : "json";
}

/** One field per argument; objects that list their own fields are opened. */
export function schemaFields(schema: Schema | null | undefined): SchemaField[] {
  return schema ? fieldsOf(schema, schema, "", 1) : [];
}

function fieldsOf(node: Schema, root: Schema, prefix: string, depth: number): SchemaField[] {
  const properties = isSchema(node.properties) ? node.properties : {};
  const required = Array.isArray(node.required) ? node.required : [];
  return Object.entries(properties).flatMap(([name, raw]) => {
    if (!isSchema(raw)) return [];
    const child = resolved(raw, root);
    const path = `${prefix}${name}`;
    const opens = isSchema(child.properties) && Object.keys(child.properties).length > 0;
    if (opens && depth < MAX_DEPTH) return fieldsOf(child, root, `${path}.`, depth + 1);
    return [
      {
        path,
        description: typeof child.description === "string" ? child.description : "",
        kind: kindOf(child, root),
        required: required.includes(name),
        options: Array.isArray(child.enum) ? child.enum.map(String) : [],
      },
    ];
  });
}

/** The submitted arguments as the tool expects them, or the paths that could not be read. */
export function readArguments(
  values: Record<string, string>,
  fields: SchemaField[],
): { arguments: { [name: string]: unknown }; invalid: string[] } {
  const result: { [name: string]: unknown } = {};
  const invalid: string[] = [];
  for (const field of fields) {
    const text = values[field.path] ?? "";
    if (text.trim() === "") continue;
    try {
      place(result, field.path, parsed(text, field.kind));
    } catch {
      invalid.push(field.path);
    }
  }
  return { arguments: result, invalid };
}

function parsed(text: string, kind: FieldKind): unknown {
  switch (kind) {
    case "number":
    case "integer": {
      const number = Number(text);
      if (!Number.isFinite(number) || (kind === "integer" && !Number.isInteger(number))) {
        throw new Error("not a number");
      }
      return number;
    }
    case "boolean":
      return text === "true";
    case "list":
      return text
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
    case "json":
      return JSON.parse(text);
    default:
      return text;
  }
}

function place(target: { [name: string]: unknown }, path: string, value: unknown) {
  const parts = path.split(".");
  const last = parts.pop() ?? path;
  let node = target;
  for (const part of parts) {
    const next = node[part];
    node = isSchema(next) ? next : ((node[part] = {}) as Schema);
  }
  node[last] = value;
}
