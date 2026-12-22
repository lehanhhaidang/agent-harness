"use client";

import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { ExpiresIn } from "@/features/tool-arguments";
import type { AnsweredQuestionResponse, InputAction, InputRequest } from "@/shared/api";
import type { FormSchema } from "@/shared/schema-form";
import { Button, CheckboxField } from "@/shared/ui";

import { QuestionForm } from "./question-form";

/** What an answer carries: nothing for `confirm`, `{choice: [ids]}` for `choose`, the values for `form`. */
export type AnswerContent = Record<string, unknown>;
/** `ok` covers a question answered elsewhere meanwhile; a field problem names the field and the rule it broke. */
export type AnswerResult =
  | "ok"
  | "not_approver"
  | "failed"
  | { field: string | null; rule: string };
export type Answer = (
  requestId: string,
  action: InputAction,
  content?: AnswerContent,
) => Promise<AnswerResult>;
export type Send = (action: InputAction, content?: AnswerContent) => Promise<void>;

/** A question the run asks the person chatting (spec P4-01): confirm, choose, or fill a form. */
export function QuestionCard({ request, onAnswer }: { request: InputRequest; onAnswer: Answer }) {
  const titleId = useId();
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<Exclude<AnswerResult, "ok"> | null>(null);

  async function send(action: InputAction, content?: AnswerContent) {
    setSending(true);
    setProblem(null);
    const result = await onAnswer(request.request_id, action, content);
    if (result !== "ok") {
      setProblem(result);
      setSending(false);
    }
  }

  return (
    <section
      aria-labelledby={titleId}
      className="flex flex-col gap-3 rounded-panel border border-primary/40 bg-surface p-3"
    >
      <div className="flex flex-col gap-0.5">
        <h2 id={titleId} className="text-sm font-semibold whitespace-pre-wrap">
          {request.message}
        </h2>
        <ExpiresIn at={request.expires_at} />
      </div>
      <QuestionBody request={request} sending={sending} send={send} />
      {problem ? <AnswerProblem problem={problem} form={request.form} /> : null}
    </section>
  );
}

function QuestionBody({
  request,
  sending,
  send,
}: {
  request: InputRequest;
  sending: boolean;
  send: Send;
}) {
  if (request.kind === "choose") {
    return <Choices request={request} sending={sending} send={send} />;
  }
  if (request.kind === "form" && request.form) {
    return <QuestionForm schema={request.form as FormSchema} sending={sending} send={send} />;
  }
  return <YesNo sending={sending} send={send} />;
}

function YesNo({ sending, send }: { sending: boolean; send: Send }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap gap-2">
      <Button className="h-8 px-3" disabled={sending} onClick={() => void send("accept")}>
        {t("widget.ask.yes")}
      </Button>
      <Button
        variant="secondary"
        className="h-8 px-3"
        disabled={sending}
        onClick={() => void send("decline")}
      >
        {t("widget.ask.no")}
      </Button>
    </div>
  );
}

/** One option is sent with a click; several are ticked and sent together. */
type ChoiceProps = { request: InputRequest; sending: boolean; send: Send };

function Choices(props: ChoiceProps) {
  return props.request.multiple ? <ManyChoices {...props} /> : <OneChoice {...props} />;
}

function DeclineButton({ sending, send }: { sending: boolean; send: Send }) {
  const { t } = useTranslation();
  return (
    <Button
      variant="ghost"
      className="h-8 px-3"
      disabled={sending}
      onClick={() => void send("decline")}
    >
      {t("widget.ask.decline")}
    </Button>
  );
}

function OneChoice({ request, sending, send }: ChoiceProps) {
  return (
    <div className="flex flex-wrap gap-2">
      {(request.options ?? []).map((option) => (
        <Button
          key={option.id}
          variant="secondary"
          className="h-8 px-3"
          disabled={sending}
          onClick={() => void send("accept", { choice: [option.id] })}
        >
          {option.label}
        </Button>
      ))}
      <DeclineButton sending={sending} send={send} />
    </div>
  );
}

function ManyChoices({ request, sending, send }: ChoiceProps) {
  const { t } = useTranslation();
  const [chosen, setChosen] = useState<string[]>([]);
  const toggle = (id: string, on: boolean) =>
    setChosen((current) => (on ? [...current, id] : current.filter((value) => value !== id)));
  return (
    <div className="flex flex-col gap-2">
      {(request.options ?? []).map((option) => (
        <CheckboxField
          key={option.id}
          label={option.label}
          checked={chosen.includes(option.id)}
          onCheckedChange={(on) => toggle(option.id, on)}
          disabled={sending}
        />
      ))}
      <div className="flex flex-wrap gap-2">
        <Button
          className="h-8 px-3"
          disabled={sending || chosen.length === 0}
          onClick={() => void send("accept", { choice: chosen })}
        >
          {t("widget.ask.send")}
        </Button>
        <DeclineButton sending={sending} send={send} />
      </div>
    </div>
  );
}

function AnswerProblem({
  problem,
  form,
}: {
  problem: Exclude<AnswerResult, "ok">;
  form?: InputRequest["form"];
}) {
  const { t } = useTranslation();
  const text =
    typeof problem === "string"
      ? t(`widget.ask.${problem}`)
      : t("widget.ask.invalid", { field: fieldTitle(form, problem.field), rule: problem.rule });
  return (
    <p role="alert" className="text-xs text-danger">
      {text}
    </p>
  );
}

function fieldTitle(form: InputRequest["form"], field: string | null): string {
  const properties = (form as FormSchema | null | undefined)?.properties ?? {};
  return field ? (properties[field]?.title ?? field) : "";
}

/** Questions of a stored answer and what the person answered; secret values never come back. */
export function AnsweredQuestions({ questions }: { questions: AnsweredQuestionResponse[] }) {
  const { t } = useTranslation();
  return (
    <ul className="flex w-full max-w-[85%] flex-col gap-1 text-sm text-muted">
      {questions.map((question, index) => (
        <li key={`${index}-${question.message}`}>
          <span className="font-medium">{question.message}</span>{" "}
          {question.action === "accept"
            ? t("widget.ask.answered", {
                answer: answerSummary(question, t("widget.ask.yes")),
              })
            : t(`widget.ask.said.${question.timed_out ? "expired" : question.action}`)}
        </li>
      ))}
    </ul>
  );
}

function answerSummary(question: AnsweredQuestionResponse, yes: string): string {
  const content = question.content ?? {};
  if (question.kind === "confirm") return yes;
  if (question.kind === "choose") {
    const labels = new Map((question.options ?? []).map((o) => [o.id, o.label]));
    const chosen = Array.isArray(content.choice) ? content.choice : [];
    return chosen.map((id) => labels.get(String(id)) ?? String(id)).join(", ");
  }
  const properties = (question.form as FormSchema | null | undefined)?.properties ?? {};
  return Object.entries(content)
    .filter(([, value]) => value !== null && value !== undefined)
    .map(([name, value]) => {
      const shown = properties[name]?.format === "secret" ? "••••" : formatValue(value);
      return `${properties[name]?.title ?? name}: ${shown}`;
    })
    .join(", ");
}

function formatValue(value: unknown): string {
  return Array.isArray(value) ? value.map(String).join(", ") : String(value);
}
