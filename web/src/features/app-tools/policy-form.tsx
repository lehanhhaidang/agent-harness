"use client";

import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { CredentialField, readCredentialValues } from "@/features/providers";
import { schemaFields } from "@/features/tools";
import type {
  AttachedToolResponse,
  PolicyLimitsResponse,
  ToolApprover,
  ToolMode,
  ToolPolicyFields,
} from "@/shared/api";
import { Button, cx, Field, FieldControl, FormError, formText, SelectField } from "@/shared/ui";

import { type ModeDraft, toDraft, toMode } from "./conditions";
import { AdvancedPolicy, hasAdvancedValues, MINUTE } from "./policy-advanced";

const MODES = ["allow", "approval", "blocked"] as const;

/** What the form needs to know about a tool, attached or about to be. */
export type PolicyTool = Pick<
  AttachedToolResponse,
  "tool" | "source" | "parameters" | "settings_schema" | "policy"
> &
  Partial<AttachedToolResponse>;

export type PolicyFormProps = {
  tool: PolicyTool;
  /** Some deployment lets visitors in without signing in, so they cannot confirm calls themselves. */
  visitors: boolean;
  limits: PolicyLimitsResponse;
  submitLabel: string;
  pending: boolean;
  error: string | null;
  onSubmit: (policy: ToolPolicyFields) => void;
  onCancel: () => void;
};

/** What the agent may do with a tool, what needs approval, and its limits (spec P3-09, item 5). */
export function PolicyForm(props: PolicyFormProps) {
  const { tool, visitors, limits, error, onSubmit } = props;
  const { t } = useTranslation();
  const fields = schemaFields(tool.parameters);
  const [draft, setDraft] = useState<ModeDraft>(() => toDraft(tool.policy));
  const [approver, setApprover] = useState<ToolApprover>(tool.approver ?? "admin");
  const [incomplete, setIncomplete] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(() => hasAdvancedValues(tool));
  const asks = draft.mode === "approval";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // In a dialog this form's events still reach a form around it.
    event.stopPropagation();
    const form = new FormData(event.currentTarget);
    const policy = toMode(draft, fields);
    if (!policy) {
      // Only an approval condition can be incomplete, and conditions live under Advanced.
      setAdvancedOpen(true);
      setIncomplete(true);
      return;
    }
    setIncomplete(false);
    onSubmit({
      policy,
      approver,
      display_label: formText(form, "display_label").trim() || null,
      timeout_seconds: optionalNumber(form, "timeout_seconds"),
      calls_per_minute: optionalNumber(form, "calls_per_minute"),
      ...(asks ? approvalFields(form) : {}),
      ...(tool.settings_schema.length
        ? { settings: readCredentialValues(form, tool.settings_schema) }
        : {}),
    });
  }

  return (
    <form onSubmit={submit} onInvalid={() => setAdvancedOpen(true)} className="flex flex-col gap-5">
      <Field label={t("appTools.displayLabel")} description={t("appTools.displayLabelHint")}>
        <FieldControl
          name="display_label"
          maxLength={100}
          defaultValue={tool.display_label ?? ""}
        />
      </Field>
      {tool.settings_schema.map((field) => (
        <CredentialField key={field.name} field={field} value={tool.settings?.[field.name]} />
      ))}
      <fieldset className="flex flex-col gap-3">
        <legend className="mb-2 text-sm font-medium">{t("appTools.mode")}</legend>
        {tool.source === "mcp" ? (
          <p className="text-xs text-warning">{t("appTools.untrustedHints")}</p>
        ) : null}
        <ModeChoice mode={draft.mode} onChange={(mode) => setDraft({ ...draft, mode })} />
      </fieldset>
      {asks ? (
        <ApproverField approver={approver} onApprover={setApprover} visitors={visitors} />
      ) : null}
      <AdvancedPolicy
        tool={tool}
        limits={limits}
        approver={approver}
        fields={fields}
        draft={draft}
        onDraft={(change) => setDraft((current) => ({ ...current, ...change }))}
        open={advancedOpen}
        onOpenChange={setAdvancedOpen}
      />
      <FormError>{incomplete ? t("appTools.incomplete") : null}</FormError>
      <FormError>{error}</FormError>
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={props.onCancel}>
          {t("common.cancel")}
        </Button>
        <Button type="submit" disabled={props.pending}>
          {props.submitLabel}
        </Button>
      </div>
    </form>
  );
}

function optionalNumber(form: FormData, name: string): number | null {
  const text = formText(form, name).trim();
  return text ? Number(text) : null;
}

function approvalFields(form: FormData): ToolPolicyFields {
  const minutes = optionalNumber(form, "approval_minutes");
  return {
    approval_timeout_seconds: minutes === null ? null : minutes * MINUTE,
    on_approval_timeout: formText(form, "on_approval_timeout") === "approve" ? "approve" : "reject",
  };
}

/** Three choices, as buttons that act as one radio group. */
function ModeChoice({ mode, onChange }: { mode: ToolMode; onChange: (mode: ToolMode) => void }) {
  const { t } = useTranslation();
  return (
    <div
      role="radiogroup"
      aria-label={t("appTools.mode")}
      className="inline-flex w-fit rounded-control border border-border bg-background p-0.5 text-xs font-medium"
    >
      {MODES.map((option) => (
        <label
          key={option}
          className={cx(
            "cursor-pointer rounded px-2.5 py-1 has-focus-visible:outline-2 has-focus-visible:outline-focus",
            mode === option ? "bg-surface text-foreground shadow-xs" : "text-muted",
          )}
        >
          <input
            type="radio"
            name="mode"
            value={option}
            checked={mode === option}
            onChange={() => onChange(option)}
            className="sr-only"
          />
          {t(`appTools.modes.${option}`)}
        </label>
      ))}
    </div>
  );
}

/** Who answers an approval request; shown once the tool asks for approval. */
function ApproverField({
  approver,
  onApprover,
  visitors,
}: {
  approver: ToolApprover;
  onApprover: (approver: ToolApprover) => void;
  visitors: boolean;
}) {
  const { t } = useTranslation();
  return (
    <SelectField
      label={t("appTools.approver")}
      description={visitors ? t("appTools.visitorsCannotConfirm") : undefined}
      value={approver}
      onValueChange={(value) => onApprover(value as ToolApprover)}
      options={[
        { value: "admin", label: t("appTools.approvers.admin") },
        { value: "end_user", label: t("appTools.approvers.end_user"), disabled: visitors },
      ]}
    />
  );
}
