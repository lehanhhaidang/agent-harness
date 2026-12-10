import type { FieldKind, SchemaField } from "@/features/tools";
import type {
  ConditionModel,
  RoleModeModel,
  RuleModel,
  RuleOperator,
  ToolMode,
} from "@/shared/api";

/** One rule while it is being edited: the value is text until it is saved. */
export type RuleDraft = { key: number; argument: string; operator: RuleOperator; value: string };

export type ModeDraft = {
  mode: ToolMode;
  /** For `approval`: ask only when the rules match. */
  conditional: boolean;
  match: "any" | "all";
  rules: RuleDraft[];
};

const EQUALITY: RuleOperator[] = ["=", "!=", "in", "not_in"];
const ORDER: RuleOperator[] = [">", ">=", "<", "<="];
const TEXT: RuleOperator[] = [
  "contains",
  "not_contains",
  "starts_with",
  "ends_with",
  "not_ends_with",
];
const EMPTY: RuleOperator[] = ["is_empty", "is_not_empty"];

const OPERATORS: Record<FieldKind, RuleOperator[]> = {
  string: [...EQUALITY, ...TEXT, ...EMPTY],
  enum: [...EQUALITY, ...EMPTY],
  list: [...TEXT, ...EQUALITY, ...EMPTY],
  number: [...ORDER, ...EQUALITY, ...EMPTY],
  integer: [...ORDER, ...EQUALITY, ...EMPTY],
  boolean: ["=", "!="],
  json: [...EQUALITY, ...ORDER, ...TEXT, ...EMPTY],
};

/** The operators that fit an argument's type. The server checks the same when it saves. */
export function operatorsFor(field: SchemaField | undefined): RuleOperator[] {
  return OPERATORS[field?.kind ?? "json"];
}

export function needsValue(operator: RuleOperator): boolean {
  return !EMPTY.includes(operator);
}

function isNumeric(field: SchemaField | undefined, operator: RuleOperator): boolean {
  return field?.kind === "number" || field?.kind === "integer" || ORDER.includes(operator);
}

function toNumber(text: string): number {
  const number = Number(text);
  if (!text.trim() || !Number.isFinite(number)) throw new Error("not a number");
  return number;
}

function valueOf(rule: RuleDraft, field: SchemaField | undefined): unknown {
  const text = rule.value.trim();
  if (!needsValue(rule.operator)) return null;
  if (!text) throw new Error("no value");
  const numeric = isNumeric(field, rule.operator);
  if (rule.operator === "in" || rule.operator === "not_in") {
    const items = text.split(",").map((item) => item.trim());
    return items.filter(Boolean).map((item) => (numeric ? toNumber(item) : item));
  }
  if (numeric) return toNumber(text);
  return field?.kind === "boolean" ? text === "true" : text;
}

/** What is saved for a role, or `null` when a rule has no usable value. */
export function toMode(draft: ModeDraft, fields: SchemaField[]): RoleModeModel | null {
  if (draft.mode !== "approval" || !draft.conditional) return { mode: draft.mode };
  if (!draft.rules.length) return null;
  try {
    const rules: RuleModel[] = draft.rules.map((rule) => ({
      argument: rule.argument,
      operator: rule.operator,
      value: valueOf(
        rule,
        fields.find((field) => field.path === rule.argument),
      ),
    }));
    return { mode: "approval", condition: { match: draft.match, rules } };
  } catch {
    return null;
  }
}

export function toDraft(saved: RoleModeModel | undefined): ModeDraft {
  const condition: ConditionModel | null | undefined = saved?.condition;
  return {
    mode: saved?.mode ?? "blocked",
    conditional: Boolean(condition),
    match: condition?.match ?? "any",
    rules: (condition?.rules ?? []).map((rule, key) => ({
      key,
      argument: rule.argument,
      operator: rule.operator,
      value: Array.isArray(rule.value) ? rule.value.join(", ") : String(rule.value ?? ""),
    })),
  };
}
