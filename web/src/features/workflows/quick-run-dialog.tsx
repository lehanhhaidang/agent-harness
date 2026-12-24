"use client";

import { type FormEvent, type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";

import type { DraftTest, Plan } from "@/shared/api";
import {
  answerOf,
  FormFieldInput,
  type FormSchema,
  initialValues,
  type Values,
} from "@/shared/schema-form";
import {
  Button,
  CheckboxField,
  DialogContent,
  DialogRoot,
  Disclosure,
  FormError,
  TextareaField,
} from "@/shared/ui";

import type { Graph, GraphNode } from "./graph";
import { useRunErrorText } from "./problem-text";

/** What the dialog asks: input for the run, or a yes to what it would really do. */
export type Stage =
  | { kind: "input"; target?: string }
  | { kind: "confirm"; target?: string; request: DraftTest; plan: Plan };

/** What was typed for Start last time, per workflow, until the page is reloaded. */
const lastInput = new Map<string, { values: Values; body: string; message: string }>();

function schemaOf(start: GraphNode | undefined): FormSchema {
  return (start?.settings.inputs as FormSchema | undefined) ?? { properties: {} };
}

/** Whether a run that starts at Start has anything to ask. */
export function asksInput(start: GraphNode) {
  return (
    Object.keys(schemaOf(start).properties).length > 0 ||
    Boolean(start.settings.webhook || start.settings.sse || start.settings.chat)
  );
}

type StageDialogProps = {
  stage: Stage;
  graph: Graph;
  workflowId: string;
  startNode?: GraphNode;
  pending: boolean;
  failure: unknown;
  onClose: () => void;
  onInput: (extra: Partial<DraftTest>) => void;
  onConfirm: () => void;
};

export function RunStageDialog(props: StageDialogProps) {
  const { t } = useTranslation();
  const { stage, onClose } = props;
  return (
    <DialogRoot open onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent
        title={t("workflows.testRun")}
        description={
          stage.kind === "confirm"
            ? t("workflows.execution.confirmHint")
            : t("workflows.testRunHint")
        }
      >
        {stage.kind === "confirm" ? (
          <ConfirmForm {...props} stage={stage} />
        ) : (
          <InputForm {...props} />
        )}
      </DialogContent>
    </DialogRoot>
  );
}

function ConfirmForm({
  stage,
  graph,
  pending,
  failure,
  onClose,
  onConfirm,
}: StageDialogProps & { stage: Extract<Stage, { kind: "confirm" }> }) {
  const { t } = useTranslation();
  const errorText = useRunErrorText();
  const { steps } = stage.plan;
  const title = (key: string) => graph.nodes.find((node) => node.key === key)?.title || key;
  const running = steps.filter((step) => step.source === "execute");
  const testData = steps.filter((step) => step.source === "pin" || step.source === "sample");
  const costly = running.filter((step) => step.costly && step.effect !== "write");
  return (
    <form className="flex flex-col gap-4 text-sm" onSubmit={(event) => submitted(event, onConfirm)}>
      <ul className="flex flex-col gap-1">
        {running
          .filter((step) => step.effect === "write")
          .map((step) => (
            <li
              key={step.key}
              className="rounded-control border border-border px-3 py-2 font-medium"
            >
              {title(step.key)}
            </li>
          ))}
      </ul>
      {testData.length ? (
        <p className="text-danger">
          {t("workflows.execution.withTestData", {
            steps: testData.map((step) => title(step.key)).join(", "),
          })}
        </p>
      ) : null}
      {costly.length ? (
        <p className="text-muted">
          {t("workflows.execution.mayCost", {
            steps: costly.map((step) => title(step.key)).join(", "),
          })}
        </p>
      ) : null}
      <FormError>{failure ? errorText(failure) : null}</FormError>
      <Actions pending={pending} onClose={onClose} label={t("workflows.execution.confirm")} />
    </form>
  );
}

function InputForm({
  workflowId,
  startNode,
  pending,
  failure,
  onClose,
  onInput,
}: StageDialogProps) {
  const { t } = useTranslation();
  const errorText = useRunErrorText();
  const schema = schemaOf(startNode);
  const last = lastInput.get(workflowId);
  const [values, setValues] = useState<Values>(() => ({
    ...initialValues(schema),
    ...last?.values,
  }));
  const [invalid, setInvalid] = useState(false);
  const required = new Set(schema.required ?? []);
  const refused = failure ? errorText(failure) : null;
  const problem = invalid ? t("workflows.invalidBody") : refused;

  function submit(event: FormEvent<HTMLFormElement>) {
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim();
    try {
      const body = text("body") ? asObject(text("body")) : null;
      const samples = text("samples") ? asObject(text("samples")) : {};
      setInvalid(false);
      lastInput.set(workflowId, { values, body: text("body"), message: text("message") });
      onInput({
        inputs: answerOf(schema, values),
        body,
        message: startNode?.settings.chat ? text("message") : null,
        samples: samples as DraftTest["samples"],
        ignore_pins: form.has("ignore_pins"),
        fresh: form.has("fresh"),
      });
    } catch {
      setInvalid(true);
    }
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => submitted(event, () => submit(event))}
    >
      {Object.entries(schema.properties).map(([name, field]) => (
        <FormFieldInput
          key={name}
          name={name}
          field={field}
          required={required.has(name)}
          value={values[name]}
          onChange={(value) => setValues((old) => ({ ...old, [name]: value }))}
          disabled={pending}
        />
      ))}
      {startNode?.settings.chat ? (
        <TextareaField
          label={t("workflows.chat.testMessage")}
          description={t("workflows.chat.testMessageHint")}
          name="message"
          rows={2}
          defaultValue={last?.message}
        />
      ) : null}
      {startNode?.settings.webhook || startNode?.settings.sse ? (
        <TextareaField
          label={t("workflows.sampleBody")}
          name="body"
          rows={4}
          defaultValue={last?.body}
          placeholder='{"title": "Hello"}'
        />
      ) : null}
      <Disclosure variant="inline" title={t("workflows.execution.advanced")}>
        <div className="flex flex-col gap-3">
          {startNode?.settings.webhook || startNode?.settings.sse ? null : (
            <TextareaField
              label={t("workflows.sampleBody")}
              name="body"
              rows={3}
              defaultValue={last?.body}
            />
          )}
          <TextareaField
            name="samples"
            label={t("workflows.editor.samples")}
            rows={3}
            placeholder={'{"fetch":{"items":[]}}'}
          />
          <CheckboxField name="fresh" label={t("workflows.execution.fresh")} />
          <CheckboxField name="ignore_pins" label={t("workflows.editor.ignore")} />
        </div>
      </Disclosure>
      <FormError>{problem}</FormError>
      <Actions pending={pending} onClose={onClose} label={t("workflows.testRun")} />
    </form>
  );
}

function Actions({
  pending,
  onClose,
  label,
}: {
  pending: boolean;
  onClose: () => void;
  label: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex justify-end gap-2">
      <Button variant="secondary" onClick={onClose}>
        {t("common.cancel")}
      </Button>
      <Button type="submit" disabled={pending}>
        {label}
      </Button>
    </div>
  );
}

/** The dialog is portaled, but React events still bubble: a form around the button must not be submitted too. */
function submitted(event: FormEvent<HTMLFormElement>, then: () => void) {
  event.preventDefault();
  event.stopPropagation();
  then();
}

function asObject(text: string): Record<string, unknown> {
  const value: unknown = JSON.parse(text);
  if (typeof value !== "object" || value === null || Array.isArray(value)) throw new TypeError();
  return value as Record<string, unknown>;
}
