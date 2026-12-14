"use client";

import { Check, Clock, Loader2, X } from "lucide-react";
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

/** One compact line per tool call, at the point of the answer where it was made. */
export function ToolActivity({ lines }: { lines: ToolLine[] }) {
  const texts = useToolTexts();
  return (
    <ul className="flex flex-col gap-1">
      {lines.map((line) => (
        <li key={line.id} className="flex items-center gap-2 text-xs text-muted">
          <StatusIcon status={line.status} />
          <span>{texts.line(line)}</span>
        </li>
      ))}
    </ul>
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
