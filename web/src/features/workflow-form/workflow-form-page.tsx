"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  apiErrorCode,
  getWorkflowForm,
  submitWorkflowForm,
  widgetClient,
  type WorkflowFormResponse,
} from "@/shared/api";
import {
  answerOf,
  FormFieldInput,
  type FormSchema,
  initialValues,
  type Values,
} from "@/shared/schema-form";
import { Button, FormError, Skeleton } from "@/shared/ui";

/** The public page of a workflow that starts from a form. Anyone with the address can send it. */
export function WorkflowFormPage({ token }: { token: string }) {
  const { t } = useTranslation();
  /** Counts the forms filled on this page: each is a submission of its own. */
  const [round, setRound] = useState(0);
  const [sent, setSent] = useState(false);
  const form = useQuery({
    queryKey: ["workflow-form", token],
    queryFn: async () =>
      (await getWorkflowForm({ client: widgetClient, path: { token }, throwOnError: true })).data,
    retry: false,
    // A form refreshed while someone fills it in could change under their hands.
    staleTime: Number.POSITIVE_INFINITY,
  });

  if (form.isError) {
    const missing = apiErrorCode(form.error) === "not_found";
    return (
      <Shell>
        <p role="alert" className="text-sm">
          {t(missing ? "workflowForm.notFound" : "errors.unknown")}
        </p>
      </Shell>
    );
  }
  if (!form.data) {
    return (
      <Shell>
        <Skeleton className="h-7 w-1/2" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-10 w-full" />
      </Shell>
    );
  }
  if (sent) {
    return (
      <Shell>
        <h1 className="text-xl font-semibold break-words">{form.data.title}</h1>
        <p role="status" className="text-sm">
          {t("workflowForm.sent")}
        </p>
        <Button
          variant="secondary"
          className="self-start"
          onClick={() => {
            setRound((count) => count + 1);
            setSent(false);
          }}
        >
          {t("workflowForm.again")}
        </Button>
      </Shell>
    );
  }
  return (
    <Shell>
      <FormToFill key={round} token={token} form={form.data} onSent={() => setSent(true)} />
    </Shell>
  );
}

function Shell({ children }: { children: ReactNode }) {
  return (
    <main className="flex min-h-dvh flex-col items-center bg-background px-4 py-10 text-foreground sm:py-16">
      <div className="flex w-full max-w-lg flex-col gap-5 rounded-panel border border-border bg-surface p-6">
        {children}
      </div>
    </main>
  );
}

function FormToFill({
  token,
  form,
  onSent,
}: {
  token: string;
  form: WorkflowFormResponse;
  onSent: () => void;
}) {
  const { t } = useTranslation();
  const schema = form.fields as FormSchema;
  const required = new Set(schema.required);
  const [values, setValues] = useState<Values>(() => initialValues(schema));
  /** Kept across retries, so sending again after a lost answer does not start a second run. */
  const [submissionId] = useState(newId);
  const send = useMutation({
    mutationFn: () =>
      submitWorkflowForm({
        client: widgetClient,
        path: { token },
        body: { values: answerOf(schema, values), submission_id: submissionId },
        throwOnError: true,
      }),
    onSuccess: onSent,
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    send.mutate();
  }

  return (
    <form className="flex flex-col gap-5" onSubmit={submit}>
      <header className="flex flex-col gap-1.5">
        <h1 className="text-xl font-semibold break-words">{form.title}</h1>
        {form.description ? (
          <p className="text-sm break-words whitespace-pre-line text-muted">{form.description}</p>
        ) : null}
      </header>
      {Object.entries(schema.properties).map(([name, field]) => (
        <FormFieldInput
          key={name}
          name={name}
          field={field}
          required={required.has(name)}
          value={values[name]}
          onChange={(value) => setValues((old) => ({ ...old, [name]: value }))}
          disabled={send.isPending}
        />
      ))}
      <FormError>{send.isError ? t(problemOf(send.error)) : null}</FormError>
      <Button type="submit" disabled={send.isPending} className="self-start">
        {t("workflowForm.send")}
      </Button>
    </form>
  );
}

function problemOf(error: unknown) {
  switch (apiErrorCode(error)) {
    case "invalid_inputs":
      return "workflowForm.invalid";
    case "not_found":
      return "workflowForm.notFound";
    case "rate_limited":
    case "too_many_runs":
      return "workflowForm.busy";
    default:
      return "errors.unknown";
  }
}

/** A random UUID. `crypto.randomUUID` is missing on pages served over plain HTTP. */
function newId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40;
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return [
    hex.slice(0, 8),
    hex.slice(8, 12),
    hex.slice(12, 16),
    hex.slice(16, 20),
    hex.slice(20),
  ].join("-");
}
