import { schemaFields } from "./schema-fields";

export type DiffLine = { text: string; changed: boolean };

type Definition = { [key: string]: unknown };

/** Everything the model reads about a tool, as lines: nothing is summarized, so nothing can hide in it. */
function definitionLines(definition: Definition): string[] {
  const { name: _name, title, description, inputSchema, ...rest } = definition;
  const schema = (inputSchema ?? {}) as Definition;
  return [
    ...(title ? [String(title)] : []),
    ...String(description ?? "").split("\n"),
    ...schemaFields(schema).map(
      (field) =>
        `${field.path}: ${field.options.join(" | ") || field.kind}${field.required ? "*" : ""} ${field.description}`,
    ),
    ...Object.entries(rest).map(([key, value]) => `${key}: ${JSON.stringify(value)}`),
  ].filter((line) => line.trim());
}

/** Both definitions as lines, marking those the other one does not have. */
export function definitionDiff(before: Definition, after: Definition) {
  const [old, now] = [definitionLines(before), definitionLines(after)];
  const mark = (lines: string[], other: string[]): DiffLine[] =>
    lines.map((text) => ({ text, changed: !other.includes(text) }));
  const result = { before: mark(old, now), after: mark(now, old) };
  const seen = [...result.before, ...result.after].some((line) => line.changed);
  if (seen) return result;
  // The difference is in a part the lines do not show (deep inside a schema): fall back to the raw text.
  const raw = (definition: Definition) => JSON.stringify(definition, null, 2).split("\n");
  return { before: mark(raw(before), raw(after)), after: mark(raw(after), raw(before)) };
}
