/** Reads submitted form values by field name. Missing fields read as empty. */
export function formText(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

/** The trimmed value, or `null` when the field is blank. */
export function formOptionalText(form: FormData, name: string): string | null {
  const value = formText(form, name).trim();
  return value === "" ? null : value;
}

/** One entry per non-blank line, trimmed. */
export function formLines(form: FormData, name: string): string[] {
  return formText(form, name)
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line !== "");
}

/** Whether a checkbox with this name was checked. */
export function formChecked(form: FormData, name: string): boolean {
  return form.get(name) !== null;
}
