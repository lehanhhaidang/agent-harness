import type {
  AppKnowledgeFilterBody,
  PropertyConditionBody,
  PropertyFieldBody,
  PropertyOperator,
  PropertyType,
} from "@/shared/api";

/** A date condition's value that means the day of the search. */
export const TODAY = "today";

const COMPARISONS: PropertyOperator[] = ["is", "is_not", "lt", "lte", "gt", "gte"];

/** The operators that fit a field's type, as the backend accepts them. */
export const OPERATORS: Record<PropertyType, PropertyOperator[]> = {
  text: ["is", "is_not", "in", "empty", "not_empty"],
  number: [...COMPARISONS, "empty", "not_empty"],
  date: [...COMPARISONS, "empty", "not_empty"],
};

export function needsValue(operator: PropertyOperator): boolean {
  return operator !== "empty" && operator !== "not_empty";
}

/** A condition being edited: the value is always text, one line per value for `in`. */
export type ConditionDraft = {
  key: number;
  field: string;
  operator: PropertyOperator;
  text: string;
  orEmpty: boolean;
};

let lastKey = 0;

export function newDraft(field: PropertyFieldBody): ConditionDraft {
  lastKey += 1;
  return {
    key: lastKey,
    field: field.name,
    operator: "is",
    text: field.type === "date" ? TODAY : "",
    orEmpty: false,
  };
}

export function toDrafts(conditions: readonly PropertyConditionBody[]): ConditionDraft[] {
  return conditions.map((condition) => {
    lastKey += 1;
    const { value } = condition;
    return {
      key: lastKey,
      field: condition.field,
      operator: condition.operator,
      text: Array.isArray(value) ? value.join("\n") : String(value ?? ""),
      orEmpty: condition.or_empty ?? false,
    };
  });
}

function draftValue(
  draft: ConditionDraft,
  type: PropertyType | undefined,
): PropertyConditionBody["value"] {
  if (!needsValue(draft.operator)) return null;
  if (draft.operator === "in") {
    return draft.text
      .split("\n")
      .map((line) => line.trim())
      .filter((line) => line !== "");
  }
  return type === "number" ? Number(draft.text) : draft.text.trim();
}

export function toConditions(
  drafts: readonly ConditionDraft[],
  fields: readonly PropertyFieldBody[],
): PropertyConditionBody[] {
  const types = new Map(fields.map((field) => [field.name, field.type]));
  return drafts.map((draft) => ({
    field: draft.field,
    operator: draft.operator,
    value: draftValue(draft, types.get(draft.field)),
    or_empty: needsValue(draft.operator) && draft.orEmpty,
  }));
}

function comparable(filters: readonly AppKnowledgeFilterBody[] | undefined): string {
  return JSON.stringify(
    (filters ?? [])
      .filter((filter) => filter.conditions.length > 0)
      .map((filter) => [
        filter.knowledge_base_id,
        filter.conditions.map((c) => [c.field, c.operator, c.value ?? null, c.or_empty ?? false]),
      ])
      .toSorted(([a], [b]) => String(a).localeCompare(String(b))),
  );
}

export function sameFilters(
  a: readonly AppKnowledgeFilterBody[] | undefined,
  b: readonly AppKnowledgeFilterBody[] | undefined,
): boolean {
  return comparable(a) === comparable(b);
}

/** A document's values as the form gives them; a blank field has no value. */
export function readPropertyValue(text: string, type: PropertyType): string | number | null {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  return type === "number" ? Number(trimmed) : trimmed;
}
