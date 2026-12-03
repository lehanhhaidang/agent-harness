import type { FormFieldResponse } from "@/shared/api";
import { CheckboxField, Field, FieldControl, SelectField } from "@/shared/ui";

/** Field kinds a provider plugin can declare (backend `FieldType`). */
export const FIELD_TYPE = {
  text: "text",
  secret: "secret",
  number: "number",
  select: "select",
  boolean: "boolean",
} as const;

/** One input for a field a provider plugin declares. Labels and help come from the plugin. */
export function CredentialField({
  field,
  value,
}: {
  field: FormFieldResponse;
  value: string | undefined;
}) {
  const initial = value ?? field.default ?? "";
  const description = field.help ?? undefined;

  if (field.type === FIELD_TYPE.boolean) {
    return (
      <CheckboxField name={field.name} label={field.label} defaultChecked={initial === "true"} />
    );
  }
  if (field.type === FIELD_TYPE.select) {
    return (
      <SelectField
        name={field.name}
        label={field.label}
        description={description}
        required={field.required}
        defaultValue={initial}
      >
        {field.options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </SelectField>
    );
  }
  return (
    <Field label={field.label} description={description}>
      <FieldControl
        name={field.name}
        type={inputType(field.type)}
        required={field.required}
        placeholder={field.placeholder ?? undefined}
        defaultValue={initial}
        autoComplete="off"
      />
    </Field>
  );
}

function inputType(type: string): string {
  if (type === FIELD_TYPE.secret) return "password";
  if (type === FIELD_TYPE.number) return "number";
  return "text";
}

/**
 * The submitted values for the declared fields. Blank fields are left out so
 * the server applies its defaults; a masked secret is sent back unchanged,
 * which keeps the stored secret.
 */
export function readCredentialValues(
  form: FormData,
  schema: FormFieldResponse[],
): Record<string, string> {
  const values: Record<string, string> = {};
  for (const field of schema) {
    const value = fieldValue(form, field);
    if (value.trim() !== "") values[field.name] = value;
  }
  return values;
}

function fieldValue(form: FormData, field: FormFieldResponse): string {
  const raw = form.get(field.name);
  if (field.type === FIELD_TYPE.boolean) return String(raw !== null);
  return typeof raw === "string" ? raw : "";
}
