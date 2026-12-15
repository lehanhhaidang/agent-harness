"use client";

import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { ArgumentList, ExpiresIn } from "@/features/tool-arguments";
import type { ApprovalDecision, InputRequest } from "@/shared/api";
import { Button } from "@/shared/ui";

import type { RequestOutcome, Waiting } from "./chat-reducer";
import { type Answer, QuestionCard } from "./question-card";
import { useToolTexts } from "./tool-activity";

/** `ok` covers a request that was decided elsewhere meanwhile: its outcome then shows on the card's line. */
export type DecisionResult = "ok" | "not_approver" | "failed";
export type Decide = (requestId: string, decision: ApprovalDecision) => Promise<DecisionResult>;

type QuestionEnd = "answered" | "declined" | "dismissed" | "expired" | "decided";
const QUESTION_END: Record<RequestOutcome, QuestionEnd> = {
  answered: "answered",
  declined: "declined",
  dismissed: "dismissed",
  expired: "expired",
  decided: "decided",
  confirmed: "decided",
  cancelled: "decided",
};

/** Approval outcomes as the approval lines name them; question outcomes have their own lines. */
const APPROVAL_OUTCOME: Record<RequestOutcome, "confirmed" | "cancelled" | "expired" | "decided"> =
  {
    confirmed: "confirmed",
    cancelled: "cancelled",
    expired: "expired",
    decided: "decided",
    answered: "confirmed",
    declined: "cancelled",
    dismissed: "cancelled",
  };

/**
 * What an answer waits for: a line per call an admin decides, a card per call the user confirms, and a card per
 * question the user answers (spec P4-01).
 */
export function WaitingRequests({
  waiting,
  onDecide,
  onAnswer,
}: {
  waiting: Waiting;
  onDecide?: Decide;
  onAnswer?: Answer;
}) {
  return (
    <div className="flex w-full max-w-[85%] flex-col gap-2">
      {waiting.requests.map((request) => {
        const outcome = waiting.outcomes[request.request_id];
        const question = request.kind !== undefined && request.kind !== "approval";
        if (outcome) {
          return question ? (
            <QuestionOutcome key={request.request_id} request={request} outcome={outcome} />
          ) : (
            <OutcomeLine key={request.request_id} request={request} outcome={outcome} />
          );
        }
        if (question) {
          return onAnswer ? (
            <QuestionCard key={request.request_id} request={request} onAnswer={onAnswer} />
          ) : null;
        }
        return request.approver === "end_user" && onDecide ? (
          <ConfirmationCard key={request.request_id} request={request} onDecide={onDecide} />
        ) : (
          <AdminLine key={request.request_id} request={request} />
        );
      })}
    </div>
  );
}

function AdminLine({ request }: { request: InputRequest }) {
  const { t } = useTranslation();
  const texts = useToolTexts();
  return (
    <div className="flex flex-col gap-0.5 rounded-control border border-border px-3 py-2 text-sm">
      <span className="font-medium">
        {t("widget.approval.waitingForAdmin", { tool: texts.name(request.tool, request.label) })}
      </span>
      <ExpiresIn at={request.expires_at} />
    </div>
  );
}

function OutcomeLine({ request, outcome }: { request: InputRequest; outcome: RequestOutcome }) {
  const { t } = useTranslation();
  const texts = useToolTexts();
  const tool = texts.name(request.tool, request.label);
  const shown = APPROVAL_OUTCOME[outcome];
  return <p className="text-sm text-muted">{t(`widget.approval.outcome.${shown}`, { tool })}</p>;
}

function QuestionOutcome({ request, outcome }: { request: InputRequest; outcome: RequestOutcome }) {
  const { t } = useTranslation();
  const ended = QUESTION_END[outcome];
  return (
    <p className="text-sm text-muted">
      {t(`widget.ask.outcome.${ended}`, { question: request.message ?? "" })}
    </p>
  );
}

/** The person chatting sees exactly what will happen, then confirms or cancels it. */
function ConfirmationCard({ request, onDecide }: { request: InputRequest; onDecide: Decide }) {
  const { t } = useTranslation();
  const texts = useToolTexts();
  const titleId = useId();
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<Exclude<DecisionResult, "ok"> | null>(null);

  async function decide(decision: ApprovalDecision) {
    setSending(true);
    setProblem(null);
    const result = await onDecide(request.request_id, decision);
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
        <h2 id={titleId} className="text-sm font-semibold">
          {t("widget.approval.confirmTitle", { tool: texts.name(request.tool, request.label) })}
        </h2>
        <ExpiresIn at={request.expires_at} />
      </div>
      <ArgumentList values={request.arguments ?? {}} descriptions={request.descriptions} />
      {problem ? (
        <p role="alert" className="text-xs text-danger">
          {t(`widget.approval.${problem}`)}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button className="h-8 px-3" disabled={sending} onClick={() => void decide("approve")}>
          {t("widget.approval.confirm")}
        </Button>
        <Button
          variant="secondary"
          className="h-8 px-3"
          disabled={sending}
          onClick={() => void decide("reject")}
        >
          {t("widget.approval.cancel")}
        </Button>
      </div>
    </section>
  );
}
