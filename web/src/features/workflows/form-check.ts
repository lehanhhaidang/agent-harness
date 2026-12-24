const FIELD_NAME = /^[A-Za-z0-9_]{1,64}$/;
const FIELD_TYPES = ["string", "number", "integer", "boolean", "array"];
const MAX_FIELDS = 10;
const MAX_TEXT = 200;

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** The subset of form schemas the API accepts for Start's inputs and the forms steps ask. */
export function formOk(schema: unknown): boolean {
  if (!isObject(schema) || schema.type !== "object" || !isObject(schema.properties)) return false;
  const allowed = new Set(["type", "properties", "required", "title", "description"]);
  if (Object.keys(schema).some((key) => !allowed.has(key))) return false;
  const properties = schema.properties;
  const fields = Object.entries(properties);
  if (fields.length < 1 || fields.length > MAX_FIELDS) return false;
  const required = schema.required ?? [];
  if (!Array.isArray(required) || required.some((name) => !(String(name) in properties)))
    return false;
  return fields.every(
    ([name, field]) =>
      FIELD_NAME.test(name) &&
      isObject(field) &&
      FIELD_TYPES.includes(String(field.type)) &&
      ["title", "description"].every(
        (key) =>
          !(key in field) || (typeof field[key] === "string" && field[key].length <= MAX_TEXT),
      ),
  );
}
