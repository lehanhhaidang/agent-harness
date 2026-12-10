"use client";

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

const ICONS: Record<Exclude<ToolLineStatus, "running">, { path: string; color: string }> = {
  succeeded: { path: "M3.5 8.5l3 3 6-6.5", color: "text-success" },
  failed: { path: "M4.5 4.5l7 7M11.5 4.5l-7 7", color: "text-danger" },
  rejected: { path: "M4.5 4.5l7 7M11.5 4.5l-7 7", color: "text-muted" },
  expired: { path: "M8 4v4l2.5 2", color: "text-muted" },
};

function StatusIcon({ status }: { status: ToolLineStatus }) {
  const running = status === "running";
  const icon = running ? { path: "M14 8a6 6 0 0 0-6-6", color: "text-primary" } : ICONS[status];
  return (
    <svg
      width="12"
      height="12"
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
      className={cx("shrink-0", icon.color, running && "animate-spin motion-reduce:animate-none")}
    >
      <path
        d={icon.path}
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
