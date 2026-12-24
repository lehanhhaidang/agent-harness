"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  answerWorkflowQuestion,
  apiErrorCode,
  getWorkflowQuestion,
  widgetClient,
  type WorkflowAnswerSubmission,
  type WorkflowQuestionResponse,
} from "@/shared/api";
import {
  answerOf,
  FormFieldInput,
  type FormSchema,
  initialValues,
  type Values,
} from "@/shared/schema-form";
import { Button, FormError, Skeleton, TextareaField } from "@/shared/ui";

import { Shell } from "./shell";

const ONCE = {
  retry: false,
  staleTime: Number.POSITIVE_INFINITY,
  gcTime: Number.POSITIVE_INFINITY,
};

async function send(token: string, body: WorkflowAnswerSubmission) {
  await answerWorkflowQuestion({ client: widgetClient, path: { token }, body, throwOnError: true });
  return true;
}

/**
 * The public page behind the buttons of a mail that a workflow sent and waits on (spec W11-08). `approved` is the
 * button of an approval: opening the page is the decision, as in the mail there is nothing else to press.
 */
export function WorkflowAnswerPage({ token, approved }: { token: string; approved?: boolean }) {
  const question = useQuery({
    ...ONCE,
    queryKey: ["workflow-question", token],
    queryFn: async () =>
      (await getWorkflowQuestion({ client: widgetClient, path: { token }, throwOnError: true }))
        .data,
  });
  const [sent, setSent] = useState(false);
  if (question.isError) return <Failed error={question.error} />;
  if (!question.data) return <Loading />;
  return (
    <Shell>
      {/* Written by the workflow's author for this page; React sets it as text, so it cannot leave the element. */}
      {question.data.css ? <style>{question.data.css}</style> : null}
      {sent ? (
        <Done />
      ) : question.data.answer_type === "approval" ? (
        <Decision token={token} question={question.data} approved={approved} />
      ) : (
        <Answer token={token} question={question.data} onSent={() => setSent(true)} />
      )}
    </Shell>
  );
}

function Loading() {
  return (
    <Shell>
      <Skeleton className="h-7 w-1/2" />
      <Skeleton className="h-10 w-full" />
    </Shell>
  );
}

function Failed({ error }: { error: unknown }) {
  return (
    <Shell>
      <Problem error={error} />
    </Shell>
  );
}

function Problem({ error }: { error: unknown }) {
  const { t } = useTranslation();
  return (
    <p role="alert" className="answer-text text-sm">
      {t(problemOf(error))}
    </p>
  );
}

function Done() {
  const { t } = useTranslation();
  return (
    <div role="status" className="flex flex-col gap-1.5">
      <h1 className="answer-title text-xl font-semibold">{t("workflowAnswer.done")}</h1>
      <p className="answer-text text-sm text-muted">{t("workflowAnswer.close")}</p>
    </div>
  );
}

type Part = { token: string; question: WorkflowQuestionResponse };

/** Records the pressed button once, also when React mounts the page twice. */
function Decision({ token, approved }: Part & { approved?: boolean }) {
  const { t } = useTranslation();
  const decision = useQuery({
    ...ONCE,
    queryKey: ["workflow-decision", token],
    queryFn: () => send(token, { approved }),
    enabled: approved !== undefined,
  });
  if (approved === undefined)
    return <p className="answer-text text-sm">{t("workflowAnswer.choose")}</p>;
  if (decision.isError) return <Problem error={decision.error} />;
  if (decision.data) return <Done />;
  return (
    <p role="status" className="answer-text text-sm">
      {t("workflowAnswer.saving")}
    </p>
  );
}

function Answer({ token, question, onSent }: Part & { onSent: () => void }) {
  const { t } = useTranslation();
  const schema = question.answer_type === "form" ? (question.form as FormSchema) : null;
  const required = new Set(schema?.required);
  const [values, setValues] = useState<Values>(() => (schema ? initialValues(schema) : {}));
  const [text, setText] = useState("");
  const answer = useMutation({
    mutationFn: () => send(token, { values: schema ? answerOf(schema, values) : { text } }),
    onSuccess: onSent,
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    answer.mutate();
  }
  return (
    <form className="flex flex-col gap-5" onSubmit={submit}>
      <header className="flex flex-col gap-1.5">
        <h1 className="answer-title text-xl font-semibold break-words">{question.title}</h1>
        <p className="answer-text text-sm break-words whitespace-pre-line text-muted">
          {question.text}
        </p>
      </header>
      {schema ? (
        Object.entries(schema.properties).map(([name, field]) => (
          <FormFieldInput
            key={name}
            name={name}
            field={field}
            required={required.has(name)}
            value={values[name]}
            onChange={(value) => setValues((old) => ({ ...old, [name]: value }))}
            disabled={answer.isPending}
          />
        ))
      ) : (
        <TextareaField
          label={t("workflowAnswer.answer")}
          name="text"
          rows={5}
          required
          maxLength={10_000}
          value={text}
          onChange={(event) => setText(event.target.value)}
          disabled={answer.isPending}
        />
      )}
      <FormError>{answer.isError ? t(problemOf(answer.error)) : null}</FormError>
      <Button type="submit" disabled={answer.isPending} className="answer-button self-start">
        {question.submit_label ?? t("workflowAnswer.submit")}
      </Button>
    </form>
  );
}

function problemOf(error: unknown) {
  switch (apiErrorCode(error)) {
    case "already_decided":
      return "workflowAnswer.already";
    case "invalid_answer":
      return "workflowAnswer.invalid";
    case "not_found":
    case "workflow_request_not_found":
      return "workflowAnswer.notFound";
    default:
      return "errors.unknown";
  }
}
