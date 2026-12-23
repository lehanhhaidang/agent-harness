"use client";

import { Check, ChevronRight, Clock, Loader2, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { cx } from "@/shared/ui";

import type { ToolLine, ToolLineStatus } from "./chat-reducer";

/** Texts of the built-in tools, under `widget.tools.native`. Several tools may share one. */
const NATIVE = {
  tavily_search: "web_search",
  brave_search: "web_search",
  searxng_search: "web_search",
  fetch_page: "fetch_page",
  http_request: "http_request",
  wikipedia_search: "wikipedia",
  wikipedia_read: "wikipedia",
  search_knowledge: "search_knowledge",
  read_document_context: "read_document",
  calculate: "calculate",
  run_code: "run_code",
  send_email: "send_email",
  current_time: "time",
  convert_timezone: "time",
  weekday: "time",
  timestamp_to_local: "time",
  local_to_timestamp: "time",
} as const;

function nativeKey(tool: string) {
  return tool in NATIVE ? NATIVE[tool as keyof typeof NATIVE] : null;
}

const PHASE = { running: "running", succeeded: "done", failed: "failed" } as const;

/**
 * What the chat calls a tool. The admin's label wins; a built-in tool has its own texts; any other one stays
 * unnamed, because its raw name can expose internal names.
 */
export function useToolTexts() {
  const { t } = useTranslation();
  return {
    name: (tool: string, label: string | null | undefined) => {
      const key = nativeKey(tool);
      if (label) return label;
      return key ? t(`widget.tools.native.${key}.name`) : t("widget.tools.generic.name");
    },
    line: ({ tool, label, status }: Pick<ToolLine, "tool" | "label" | "status">) => {
      if (status === "rejected") return t("widget.tools.rejected");
      if (status === "expired") return t("widget.tools.expired");
      const phase = PHASE[status];
      if (label) return t(`widget.tools.labelled.${phase}`, { label });
      const key = nativeKey(tool);
      return key ? t(`widget.tools.native.${key}.${phase}`) : t(`widget.tools.generic.${phase}`);
    },
  };
}

/** Its call shows as a question card, so a line about it would only repeat that. */
const QUESTION_TOOL = "ask_user";
const ROW = "flex items-center gap-2 text-xs text-muted";

/**
 * The tool calls made at one point of the answer, in one row: the call that runs now, then what was done. Several
 * different calls fold into "3 steps", which opens to the list.
 */
export function ToolActivity({ lines }: { lines: ToolLine[] }) {
  const { t } = useTranslation();
  const texts = useToolTexts();
  const rows = lines
    .filter((line) => line.tool !== QUESTION_TOOL)
    .map((line) => ({ id: line.id, status: line.status, text: texts.line(line) }));
  const running = rows.findLast((row) => row.status === "running");
  const shown = running ?? rows.at(-1);
  if (!shown) return null;
  if (running || rows.every((row) => row.text === shown.text)) {
    return (
      <div className={ROW}>
        <StatusIcon status={shown.status} />
        <span>{shown.text}</span>
      </div>
    );
  }
  return (
    <details className="group text-xs text-muted">
      <summary className="flex w-fit cursor-pointer list-none items-center gap-2 rounded-control hover:text-foreground focus-visible:outline-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">
        <StatusIcon status="succeeded" />
        {t("widget.tools.steps", { count: rows.length })}
        <ChevronRight
          size={12}
          aria-hidden="true"
          className="-ml-1 transition-transform group-open:rotate-90 motion-reduce:transition-none"
        />
      </summary>
      <ul className="mt-1 flex flex-col gap-1 pl-5">
        {rows.map((row) => (
          <li key={row.id} className={ROW}>
            <StatusIcon status={row.status} />
            <span>{row.text}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

const STATUS_ICONS: Record<ToolLineStatus, { icon: typeof Loader2; className: string }> = {
  running: { icon: Loader2, className: "animate-spin text-primary motion-reduce:animate-none" },
  succeeded: { icon: Check, className: "text-success" },
  failed: { icon: X, className: "text-danger" },
  rejected: { icon: X, className: "text-muted" },
  expired: { icon: Clock, className: "text-muted" },
};

function StatusIcon({ status }: { status: ToolLineStatus }) {
  const { icon: Icon, className } = STATUS_ICONS[status];
  return <Icon size={12} aria-hidden="true" className={cx("shrink-0", className)} />;
}
