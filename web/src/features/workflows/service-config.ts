import type {
  ServiceFieldResponse as ServiceField,
  ServiceOperationResponse as ServiceOperation,
  ServiceResponse as Service,
} from "@/shared/api";

import { formOk } from "./form-check";

type Settings = Record<string, unknown>;

/** What a new step for each service starts with. */
export const serviceDefaults = {
  coingecko: { operation: "price", coin_ids: "bitcoin", currencies: "usd" },
  quickchart: { operation: "chart", type: "line", mode: "lists" },
  notion: { operation: "rows", credential_id: "" },
  x: { operation: "search", credential_id: "" },
  google_sheets: { operation: "rows", credential_id: "" },
  gmail: { operation: "message_send", credential_id: "" },
} satisfies Record<string, Settings>;

/** Settings every operation has; the API has the same list. */
const COMMON = ["operation", "credential_id", "source", "retry", "on_error"];
const ID = /^[0-9a-f]{8}-?([0-9a-f]{4}-?){3}[0-9a-f]{12}$/i;

function empty(value: unknown): boolean {
  if (value === undefined || value === null || value === "") return true;
  return typeof value === "object" && Object.keys(value).length === 0;
}

function matches(wanted: Record<string, unknown[]>, fields: ServiceField[], settings: Settings) {
  return Object.entries(wanted).every(([name, values]) => {
    const given = settings[name];
    const value = empty(given) ? fields.find((field) => field.name === name)?.default : given;
    return values.includes(value);
  });
}

export function operationOf(service: Service, settings: Settings): ServiceOperation | undefined {
  return service.operations.find((operation) => operation.name === settings.operation);
}

/** The fields that count with these settings. */
export function fieldsOf(operation: ServiceOperation, settings: Settings): ServiceField[] {
  return shownOf(operation.fields, settings);
}

export function shownOf(fields: ServiceField[], settings: Settings): ServiceField[] {
  return fields.filter((field) => matches(field.shown, fields, settings));
}

/** Another operation: only settings it has too are kept. */
export function withOperation(service: Service, settings: Settings, name: string): Settings {
  const next = service.operations.find((operation) => operation.name === name);
  const known = new Set([...COMMON, ...(next?.fields.map((field) => field.name) ?? [])]);
  const kept = Object.entries(settings).filter(([key]) => known.has(key));
  return { ...Object.fromEntries(kept), operation: name };
}

/** The settings of the API's `Service.check`, so problems show while editing. */
export function serviceProblems(
  service: Service,
  settings: Settings,
): (string | [string, string])[] {
  const operation = operationOf(service, settings);
  if (!operation) return ["operation"];
  const found: (string | [string, string])[] = [];
  const credential = settings.credential_id;
  if (empty(credential)) {
    if (service.credential === "required" || credential === "")
      found.push(["credential_id", "setting_required"]);
  } else if (service.credential === "none" || !ID.test(String(credential)))
    found.push("credential_id");
  const source = settings.source as { node_key?: string } | null | undefined;
  if (source === undefined || source === null) {
    if (operation.rows_when && matches(operation.rows_when, operation.fields, settings))
      found.push(["source", "setting_required"]);
  } else if (!source.node_key) found.push("source");
  const names = new Set(operation.fields.map((field) => field.name));
  for (const name of Object.keys(settings))
    if (!COMMON.includes(name) && !names.has(name)) found.push(name);
  for (const field of fieldsOf(operation, settings)) {
    const value = settings[field.name];
    if (empty(value)) {
      if (field.required && (field.default ?? null) === null)
        found.push([field.name, "setting_required"]);
    } else if (!fits(field, value)) found.push(field.name);
  }
  return found;
}

function rowFits(columns: ServiceField[], row: unknown): boolean {
  if (typeof row !== "object" || row === null || Array.isArray(row)) return false;
  const given = row as Settings;
  const names = new Set(columns.map((column) => column.name));
  if (!Object.keys(given).every((name) => names.has(name))) return false;
  return shownOf(columns, given).every((column) =>
    empty(given[column.name])
      ? !column.required || (column.default ?? null) !== null
      : fits(column, given[column.name]),
  );
}

function fits(field: ServiceField, value: unknown): boolean {
  if (typeof value === "string" && value.includes("{{")) return true;
  switch (field.kind) {
    case "choice":
      return field.choices.includes(String(value));
    case "list":
      return typeof value === "string" || Array.isArray(value);
    case "rows":
      return Array.isArray(value) && value.every((row) => rowFits(field.columns, row));
    case "number": {
      const number = typeof value === "boolean" ? Number.NaN : Number(value);
      return (
        Number.isFinite(number) &&
        number >= (field.low ?? -Infinity) &&
        number <= (field.high ?? Infinity)
      );
    }
    case "flag":
      return typeof value === "boolean" || /^\s*(true|false)\s*$/i.test(String(value));
    case "form":
      return formOk(value);
    case "json":
      if (typeof value !== "string") return true;
      try {
        JSON.parse(value);
        return true;
      } catch {
        return false;
      }
    default:
      return typeof value === "string";
  }
}
