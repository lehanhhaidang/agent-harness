"use client";

import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { ArgumentList, ExpiresIn } from "@/features/tool-arguments";
import type { ApprovalDecision, InputRequest } from "@/shared/api";
import { Button } from "@/shared/ui";

import type { RequestOutcome, Waiting } from "./chat-reducer";
import { useToolTexts } from "./tool-activity";

/** `ok` covers a request that was decided elsewhere meanwhile: its outcome then shows on the card's line. */
export type DecisionResult = "ok" | "not_approver" | "failed";
export type Decide = (requestId: string, decision: ApprovalDecision) => Promise<DecisionResult>;

/** What an answer waits for: a line per call an admin decides, a card per call the user confirms. */
export function WaitingRequests({ waiting, onDecide }: { waiting: Waiting; onDecide?: Decide }) {
  return (
    <div className="flex w-full max-w-[85%] flex-col gap-2">
      {waiting.requests.map((request) => {
        const outcome = waiting.outcomes[request.request_id];
        if (outcome) {
          return <OutcomeLine key={request.request_id} request={request} outcome={outcome} />;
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
  return <p className="text-sm text-muted">{t(`widget.approval.outcome.${outcome}`, { tool })}</p>;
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
