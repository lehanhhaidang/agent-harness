"use client";

import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { CredentialField, readCredentialValues } from "@/features/providers";
import { schemaFields } from "@/features/tools";
import type {
  AttachedToolResponse,
  PolicyLimitsResponse,
  RoleResponse,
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
  "tool" | "source" | "parameters" | "settings_schema" | "modes"
> &
  Partial<AttachedToolResponse>;

export type PolicyFormProps = {
  tool: PolicyTool;
  roles: RoleResponse[];
  /** The role that visitors who did not sign in get, if any. */
  anonymousRole: string | null;
  limits: PolicyLimitsResponse;
  submitLabel: string;
  pending: boolean;
  error: string | null;
  onSubmit: (policy: ToolPolicyFields) => void;
  onCancel: () => void;
};

/** Who may use a tool in this app, what needs approval, and its limits (spec P3-09, item 5). */
export function PolicyForm(props: PolicyFormProps) {
  const { tool, roles, anonymousRole, limits, error, onSubmit } = props;
  const { t } = useTranslation();
  const fields = schemaFields(tool.parameters);
  const [drafts, setDrafts] = useState<Record<string, ModeDraft>>(() =>
    Object.fromEntries(roles.map((role) => [role.id, toDraft(tool.modes[role.id])])),
  );
  const [approver, setApprover] = useState<ToolApprover>(tool.approver ?? "admin");
  const [incomplete, setIncomplete] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(() => hasAdvancedValues(tool));
  const draftOf = (role: RoleResponse) => drafts[role.id] ?? toDraft(undefined);
  const asks = roles.some((role) => draftOf(role).mode === "approval");
  const visitorsAsk = roles.some(
    (role) => role.name === anonymousRole && draftOf(role).mode === "approval",
  );

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // In a dialog this form's events still reach a form around it.
    event.stopPropagation();
    const form = new FormData(event.currentTarget);
    const modes: NonNullable<ToolPolicyFields["modes"]> = {};
    for (const role of roles) {
      const mode = toMode(draftOf(role), fields);
      if (!mode) {
        // Only an approval condition can be incomplete, and conditions live under Advanced.
        setAdvancedOpen(true);
        setIncomplete(true);
        return;
      }
      modes[role.id] = mode;
    }
    setIncomplete(false);
    onSubmit({
      modes,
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
        <legend className="mb-2 text-sm font-medium">{t("appTools.who")}</legend>
        {tool.source === "mcp" ? (
          <p className="text-xs text-warning">{t("appTools.untrustedHints")}</p>
        ) : null}
        {roles.map((role) => (
          <ModeChoice
            key={role.id}
            role={role}
            mode={draftOf(role).mode}
            onChange={(mode) => setDrafts({ ...drafts, [role.id]: { ...draftOf(role), mode } })}
          />
        ))}
      </fieldset>
      {asks ? (
        <ApproverField approver={approver} onApprover={setApprover} visitorsAsk={visitorsAsk} />
      ) : null}
      <AdvancedPolicy
        tool={tool}
        limits={limits}
        approver={approver}
        fields={fields}
        askingRoles={roles.filter((role) => draftOf(role).mode === "approval")}
        draftOf={draftOf}
        onDraft={(roleId, change) =>
          setDrafts((current) => ({
            ...current,
            [roleId]: { ...(current[roleId] ?? toDraft(undefined)), ...change },
          }))
        }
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

/** Three choices per role, as buttons that act as one radio group. */
function ModeChoice({
  role,
  mode,
  onChange,
}: {
  role: RoleResponse;
  mode: ToolMode;
  onChange: (mode: ToolMode) => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <span className="text-sm">{role.name}</span>
      <div
        role="radiogroup"
        aria-label={t("appTools.modeFor", { role: role.name })}
        className="inline-flex rounded-control border border-border bg-background p-0.5 text-xs font-medium"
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
              name={`mode:${role.id}`}
              value={option}
              checked={mode === option}
              onChange={() => onChange(option)}
              className="sr-only"
            />
            {t(`appTools.modes.${option}`)}
          </label>
        ))}
      </div>
    </div>
  );
}

/** Who answers an approval request; shown once any role asks for approval. */
function ApproverField({
  approver,
  onApprover,
  visitorsAsk,
}: {
  approver: ToolApprover;
  onApprover: (approver: ToolApprover) => void;
  visitorsAsk: boolean;
}) {
  const { t } = useTranslation();
  return (
    <SelectField
      label={t("appTools.approver")}
      description={visitorsAsk ? t("appTools.visitorsCannotConfirm") : undefined}
      value={approver}
      onValueChange={(value) => onApprover(value as ToolApprover)}
      options={[
        { value: "admin", label: t("appTools.approvers.admin") },
        { value: "end_user", label: t("appTools.approvers.end_user"), disabled: visitorsAsk },
      ]}
    />
  );
}
