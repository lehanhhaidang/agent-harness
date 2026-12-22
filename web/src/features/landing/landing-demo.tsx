"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, cx } from "@/shared/ui";

type DemoTab = "approval" | "rag" | "embed";
type Decision = "approved" | "rejected" | null;

const DEMO_TABS: readonly DemoTab[] = ["approval", "rag", "embed"];
const MINI_NAV = ["Overview", "Roles & prompts", "Knowledge", "Tools", "Deployments"] as const;

const DECISION_STYLES: Record<Exclude<Decision, null>, string> = {
  approved: "bg-success/15 text-success",
  rejected: "bg-danger/15 text-danger",
};

/** Interactive console window previewing Human Approval, Permission-aware RAG, and Web Widget. */
export function LandingDemo() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<DemoTab>("approval");
  const [decision, setDecision] = useState<Decision>(null);

  return (
    <div className="overflow-hidden rounded-panel border border-border bg-surface shadow-xl">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-background/55 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <span aria-hidden="true" className="size-2.5 rounded-full bg-muted/35" />
          <span aria-hidden="true" className="size-2.5 rounded-full bg-muted/35" />
          <span aria-hidden="true" className="size-2.5 rounded-full bg-muted/35" />
          <span className="ml-2 font-mono text-xs text-muted">
            localhost:3000 / apps / support-assistant
          </span>
        </div>
        <div
          role="tablist"
          aria-label="Demo scenarios"
          className="flex flex-wrap items-center gap-1"
        >
          {DEMO_TABS.map((item) => (
            <button
              key={item}
              type="button"
              role="tab"
              aria-selected={tab === item}
              onClick={() => setTab(item)}
              className={cx(
                "cursor-pointer rounded-control px-3 py-1 text-xs font-medium transition-colors",
                tab === item
                  ? "bg-foreground/9 text-foreground"
                  : "text-muted hover:text-foreground",
              )}
            >
              {t(`landing.demo.tabs.${item}`)}
            </button>
          ))}
        </div>
      </div>

      <div className="grid min-h-[320px] divide-y divide-border md:grid-cols-[200px_minmax(0,1fr)] md:divide-x md:divide-y-0">
        <div className="hidden flex-col justify-between bg-background/40 p-3 text-xs md:flex">
          <div className="space-y-4">
            <div className="flex items-center gap-2 px-2 py-1 font-semibold">
              <span aria-hidden="true" className="size-2 rounded-full bg-success" />
              <span>Support Assistant</span>
            </div>
            <div className="space-y-1 text-muted">
              {MINI_NAV.map((label, index) => {
                const active =
                  (tab === "approval" && index === 3) ||
                  (tab === "rag" && index === 2) ||
                  (tab === "embed" && index === 4);
                return (
                  <div
                    key={label}
                    className={cx(
                      "rounded-control px-2.5 py-1.5",
                      active && "bg-foreground/8 font-medium text-foreground",
                    )}
                  >
                    {label}
                  </div>
                );
              })}
            </div>
          </div>
          <div className="flex items-center justify-between border-t border-border px-2 pt-2.5 text-muted">
            <span>{t("readiness.title")}</span>
            <span className="font-medium text-success">{t("readiness.ready")}</span>
          </div>
        </div>

        <div className="p-6">
          {tab === "approval" ? (
            <ApprovalScenario decision={decision} onDecide={setDecision} />
          ) : null}
          {tab === "rag" ? <RagScenario /> : null}
          {tab === "embed" ? <EmbedScenario /> : null}
        </div>
      </div>
    </div>
  );
}

function ApprovalScenario({
  decision,
  onDecide,
}: {
  decision: Decision;
  onDecide: (next: Decision) => void;
}) {
  const { t } = useTranslation();
  const statusClass = decision ? DECISION_STYLES[decision] : "bg-warning/15 text-warning";
  const statusText = decision
    ? t(`landing.demo.approval.${decision}`)
    : t("landing.demo.approval.paused");

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-sm font-semibold">
            {t("landing.demo.approval.title")}
            <code className="ml-2 rounded bg-foreground/7 px-1.5 py-0.5 text-xs font-normal text-muted">
              billing.issue_refund
            </code>
          </div>
          <p className="mt-0.5 text-xs text-muted">{t("landing.demo.approval.meta")}</p>
        </div>
        <span className={cx("rounded-full px-2.5 py-0.5 text-xs font-medium", statusClass)}>
          {statusText}
        </span>
      </div>

      <div className="grid gap-2 rounded-control border border-border bg-background p-3 font-mono text-xs sm:grid-cols-3">
        <div>
          <span className="text-muted">order_id:</span> &quot;ORD-8841&quot;
        </div>
        <div>
          <span className="text-muted">amount_usd:</span> 149.00
        </div>
        <div>
          <span className="text-muted">reason:</span> &quot;Duplicate charge&quot;
        </div>
      </div>

      <div className="space-y-1.5 rounded-control border border-border bg-background/50 p-3 text-xs">
        <div className="font-medium text-muted">{t("landing.demo.approval.conversation")}</div>
        <p>
          <span className="text-muted">{t("approvals.user")}</span>{" "}
          {t("landing.demo.approval.userLine")}
        </p>
        <p>
          <span className="text-muted">{t("approvals.assistant")}</span>{" "}
          {t("landing.demo.approval.assistantLine")}
        </p>
      </div>

      <div className="flex items-center justify-end gap-2 pt-1">
        {decision ? (
          <Button variant="secondary" className="h-8 px-3 text-xs" onClick={() => onDecide(null)}>
            {t("landing.demo.approval.reset")}
          </Button>
        ) : (
          <>
            <Button
              variant="secondary"
              className="h-8 px-3 text-xs"
              onClick={() => onDecide("rejected")}
            >
              {t("landing.demo.approval.reject")}
            </Button>
            <Button className="h-8 px-3 text-xs" onClick={() => onDecide("approved")}>
              {t("landing.demo.approval.approve")}
            </Button>
          </>
        )}
      </div>
    </div>
  );
}

function RagScenario() {
  const { t } = useTranslation();
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm font-semibold">{t("landing.demo.rag.title")}</div>
        <span className="rounded-full border border-border px-2.5 py-0.5 font-mono text-xs text-muted">
          {t("landing.demo.rag.badge")}
        </span>
      </div>

      <div className="divide-y divide-border rounded-control border border-border bg-background text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-3">
          <div className="min-w-0">
            <span className="font-medium">pricing-2026.md</span>
            <span className="ml-2 text-muted">{t("landing.demo.rag.doc1")}</span>
          </div>
          <span className="font-mono text-success">0.91 · {t("landing.demo.rag.allowed")}</span>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-3">
          <div className="min-w-0">
            <span className="font-medium">onboarding-guide.pdf</span>
            <span className="ml-2 text-muted">{t("landing.demo.rag.doc2")}</span>
          </div>
          <span className="font-mono text-success">0.84 · {t("landing.demo.rag.allowed")}</span>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-3 opacity-50">
          <div className="min-w-0">
            <span className="font-medium line-through">internal-sla-margins.docx</span>
            <span className="ml-2 text-muted">{t("landing.demo.rag.doc3")}</span>
          </div>
          <span className="font-mono text-danger">{t("landing.demo.rag.filtered")}</span>
        </div>
      </div>
    </div>
  );
}

function EmbedScenario() {
  const { t } = useTranslation();
  return (
    <div className="grid items-start gap-4 sm:grid-cols-[minmax(0,1fr)_270px]">
      <div className="space-y-3">
        <div className="text-sm font-semibold">{t("landing.demo.embed.title")}</div>
        <p className="text-xs leading-relaxed text-muted">{t("landing.demo.embed.desc")}</p>
        <pre className="overflow-x-scroll rounded-control border border-border bg-background p-3 font-mono text-[11px] leading-5 text-muted">
          {`<script src="https://chat.app/embed.js"\n  data-app-code="app_9f8e2c" defer></script>`}
        </pre>
      </div>
      <div className="overflow-hidden rounded-panel border border-border bg-background text-xs">
        <div className="flex items-center justify-between border-b border-border bg-surface px-3 py-2">
          <span className="font-semibold">Support Assistant</span>
          <span aria-hidden="true" className="size-2 rounded-full bg-success" />
        </div>
        <div className="space-y-2.5 p-3">
          <div className="ml-auto w-fit max-w-[85%] rounded-xl bg-primary px-3 py-1.5 text-primary-foreground">
            {t("landing.demo.embed.question")}
          </div>
          <div className="w-fit max-w-[92%] rounded-xl border border-border bg-surface px-3 py-2 leading-relaxed">
            <p>{t("landing.demo.embed.answer")}</p>
            <div className="mt-1 text-[11px] text-muted">{t("landing.demo.embed.source")}</div>
          </div>
        </div>
      </div>
    </div>
  );
}
