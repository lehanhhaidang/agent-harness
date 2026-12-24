"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { WorkflowRequests } from "@/features/workflows";

import { useMembers } from "@/features/members";
import { ArgumentList, ExpiresIn } from "@/features/tool-arguments";
import { type ApprovalResponse, type ApprovalStatus, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import {
  Badge,
  type BadgeTone,
  Button,
  FormDialog,
  FormError,
  formOptionalText,
  ListCard,
  PageHeader,
  Skeleton,
  Tabs,
  TextareaField,
  useToast,
} from "@/shared/ui";

import { useApprovals, useDecideApproval } from "./approval-queries";

type Tab = "pending" | "decided";

/** Tool calls that wait for an admin, oldest first, and those already decided (spec P3-09, item 7). */
export function ApprovalsPage() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>("pending");
  return (
    <>
      <PageHeader title={t("approvals.title")} description={t("approvals.description")} />
      <WorkflowRequests />
      <Tabs
        label={t("approvals.title")}
        value={tab}
        onValueChange={(value) => setTab(value as Tab)}
        items={(["pending", "decided"] as const).map((value) => ({
          value,
          label: t(`approvals.tabs.${value}`),
          content: <ApprovalList status={value} />,
        }))}
      />
    </>
  );
}

function ApprovalList({ status }: { status: Tab }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const approvals = useApprovals(status);
  if (approvals.isError) return <FormError>{errorText(approvals.error)}</FormError>;
  if (!approvals.data) return <ApprovalsSkeleton label={t("common.loading")} />;
  if (!approvals.data.approvals.length) {
    return <p className="text-sm text-muted">{t(`approvals.empty.${status}`)}</p>;
  }
  return (
    <ListCard>
      {approvals.data.approvals.map((approval) => (
        <ApprovalRow key={approval.id} approval={approval} />
      ))}
    </ListCard>
  );
}

const TONES: Record<ApprovalStatus, BadgeTone> = {
  pending: "warning",
  approved: "success",
  rejected: "danger",
  cancelled: "neutral",
  answered: "success",
  declined: "neutral",
};

function ApprovalsSkeleton({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="skeleton-reveal">
      <ListCard>
        {[0, 1].map((i) => (
          <div key={i} className="flex flex-col gap-3 p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex flex-col gap-1.5">
                <div className="flex items-center gap-2">
                  <Skeleton className="h-4 w-32" />
                  <Skeleton className="h-5 w-24 rounded" />
                </div>
                <Skeleton className="h-3 w-64" />
              </div>
              <Skeleton className="h-5 w-20 rounded-full" />
            </div>
            <Skeleton className="h-14 w-full rounded-control" />
            <div className="flex justify-end gap-2">
              <Skeleton className="h-9 w-20" />
              <Skeleton className="h-9 w-24" />
            </div>
          </div>
        ))}
      </ListCard>
    </div>
  );
}

function ApprovalRow({ approval }: { approval: ApprovalResponse }) {
  const { t } = useTranslation();
  const format = useFormat();
  const pending = approval.status === "pending";
  const who = approval.user_name
    ? `${approval.user_name} (${approval.user_subject})`
    : approval.user_subject;
  return (
    <article className="flex flex-col gap-3 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-medium">{approval.label ?? approval.tool}</h2>
            {approval.label ? (
              <code className="rounded bg-foreground/6 px-1.5 py-0.5 text-[11px] text-muted">
                {approval.tool}
              </code>
            ) : null}
          </div>
          <p className="text-xs text-muted">
            {t("approvals.askedBy", { app: approval.app_name, who })}
            {" · "}
            {t("approvals.askedAt", { when: format.dateTime(approval.created_at) })}
          </p>
        </div>
        <div className="shrink-0">
          {pending ? (
            <ExpiresIn at={approval.expires_at} />
          ) : (
            <Badge tone={TONES[approval.status]}>{t(`approvals.status.${approval.status}`)}</Badge>
          )}
        </div>
      </div>
      <div className="rounded-control border border-border bg-background/60 p-3">
        <ArgumentList values={approval.arguments} descriptions={approval.descriptions} />
      </div>
      <details className="text-sm" open={pending}>
        <summary className="cursor-pointer text-xs font-medium text-muted hover:text-foreground">
          {t("approvals.conversation")}
        </summary>
        <ol className="mt-2 flex flex-col gap-2.5 border-l border-border pl-3 text-xs">
          {approval.recent.map((turn, index) => (
            // The turns of a request never change, so the position identifies one.
            <li key={index} className="flex flex-col gap-1">
              {turn.query ? (
                <p className="whitespace-pre-wrap">
                  <span className="text-muted">{t("approvals.user")}</span> {turn.query}
                </p>
              ) : null}
              {turn.answer ? (
                <p className="whitespace-pre-wrap">
                  <span className="text-muted">{t("approvals.assistant")}</span> {turn.answer}
                </p>
              ) : null}
            </li>
          ))}
        </ol>
      </details>
      {pending ? <DecisionButtons approval={approval} /> : <DecisionLine approval={approval} />}
    </article>
  );
}

function DecisionButtons({ approval }: { approval: ApprovalResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const decide = useDecideApproval();
  const path = { request_id: approval.id };
  const error = decide.isError ? errorText(decide.error) : null;
  return (
    <div className="flex flex-col gap-2">
      <FormError>{error}</FormError>
      <div className="flex justify-end gap-2">
        <FormDialog
          label={t("approvals.reject")}
          variant="secondary"
          title={t("approvals.rejectTitle")}
          cancelLabel={t("common.cancel")}
          pending={decide.isPending}
          error={error}
          onOpen={decide.reset}
          onSubmit={(form, close) =>
            decide.mutate(
              { path, body: { decision: "reject", reason: formOptionalText(form, "reason") } },
              {
                onSuccess: () => {
                  toast.add({ title: t("approvals.status.rejected") });
                  close();
                },
              },
            )
          }
        >
          <TextareaField
            name="reason"
            label={t("approvals.reason")}
            description={t("approvals.reasonHint")}
            maxLength={500}
          />
        </FormDialog>
        <Button
          disabled={decide.isPending}
          onClick={() =>
            decide.mutate(
              { path, body: { decision: "approve" } },
              { onSuccess: () => toast.add({ title: t("approvals.status.approved") }) },
            )
          }
        >
          {t("approvals.approve")}
        </Button>
      </div>
    </div>
  );
}

function DecisionLine({ approval }: { approval: ApprovalResponse }) {
  const { t } = useTranslation();
  const format = useFormat();
  const members = useMembers();
  const [kind, id] = (approval.decided_by ?? "").split(":");
  const member = members.data?.find((candidate) => candidate.account_id === id);
  const names: Record<string, string> = {
    account: member?.name ?? t("approvals.by.removedAdmin"),
    end_user: t("approvals.by.end_user"),
    system: t("approvals.by.timeout"),
  };
  return (
    <p className="text-sm text-muted">
      {t("approvals.decided", {
        who: names[kind ?? ""] ?? "",
        when: approval.decided_at ? format.dateTime(approval.decided_at) : "",
      })}
      {approval.reason ? ` ${t("approvals.note", { reason: approval.reason })}` : null}
    </p>
  );
}
