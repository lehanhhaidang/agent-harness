"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslation } from "react-i18next";

import {
  answerWorkflowRequestMutation,
  listWorkflowRequestsOptions,
  listWorkflowRequestsQueryKey,
  useApiErrorText,
  type WorkflowRequestResponse,
} from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import { Button, FormError, ListCard } from "@/shared/ui";

const REQUESTS_POLL_MS = 10_000;

/** What running workflows ask owners and admins, answered here (spec P4-06, item 8). */
export function WorkflowRequests() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const requests = useQuery({
    ...listWorkflowRequestsOptions(),
    refetchInterval: REQUESTS_POLL_MS,
  });
  if (requests.isError) return <FormError>{errorText(requests.error)}</FormError>;
  if (!requests.data?.length) return null;
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-sm font-semibold">{t("workflows.requests.title")}</h2>
      <ListCard>
        {requests.data.map((request) => (
          <RequestRow key={request.id} request={request} />
        ))}
      </ListCard>
    </section>
  );
}

function RequestRow({ request }: { request: WorkflowRequestResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const queryClient = useQueryClient();
  const answer = useMutation({
    ...answerWorkflowRequestMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: listWorkflowRequestsQueryKey() }),
  });
  const send = (action: "accept" | "decline", content?: Record<string, unknown>) =>
    answer.mutate({ path: { request_id: request.id }, body: { action, content: content ?? null } });
  const options = (request.details.options as { id: string; label: string }[] | undefined) ?? [];
  return (
    <div className="flex flex-col gap-2 px-4 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span className="font-medium text-foreground">{request.workflow_name}</span>
        <code>{request.node_key}</code>
        <Link
          href={ROUTES.workflowRuns(request.workflow_id, request.run_id)}
          className="text-primary hover:underline"
        >
          {t("workflows.requests.openRun")}
        </Link>
      </div>
      <p className="whitespace-pre-wrap">{request.message}</p>
      {request.kind === "tool" ? (
        <pre className="overflow-x-scroll rounded-control bg-foreground/6 p-2 text-xs">
          {JSON.stringify(request.details, null, 2)}
        </pre>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {request.kind === "choose" ? (
          options.map((option) => (
            <Button
              key={option.id}
              variant="secondary"
              disabled={answer.isPending}
              onClick={() => send("accept", { choice: [option.id] })}
            >
              {option.label}
            </Button>
          ))
        ) : (
          <Button disabled={answer.isPending} onClick={() => send("accept")}>
            {request.kind === "confirm"
              ? t("workflows.requests.yes")
              : t("workflows.requests.approve")}
          </Button>
        )}
        <Button variant="ghost" disabled={answer.isPending} onClick={() => send("decline")}>
          {request.kind === "confirm" ? t("workflows.requests.no") : t("workflows.requests.reject")}
        </Button>
      </div>
      <FormError>{answer.isError ? errorText(answer.error) : null}</FormError>
    </div>
  );
}
