"use client";

import { Popover } from "@base-ui/react/popover";
import { ListChecks, TriangleAlert } from "lucide-react";
import { useTranslation } from "react-i18next";

import { cx } from "@/shared/ui";

import type { Problem } from "./checks";
import type { Graph } from "./graph";
import { useProblemText } from "./problem-text";

/**
 * The top bar's Checklist: how many problems block publishing, and each one with its step; choosing one selects
 * the step (spec P4-06, item 4). It lists every problem at all times, even those not shown on fields yet.
 */
export function Checklist({
  problems,
  graph,
  open,
  onOpenChange,
  onSelect,
}: {
  problems: Problem[];
  graph: Graph;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSelect: (node: string) => void;
}) {
  const { t } = useTranslation();
  const text = useProblemText();
  const titleOf = (key: string | null) => {
    const node = graph.nodes.find((item) => item.key === key);
    return node
      ? node.title || t(`workflows.nodes.${node.type}`)
      : t("workflows.checklist.workflow");
  };
  return (
    <Popover.Root open={open} onOpenChange={onOpenChange}>
      <Popover.Trigger
        aria-label={
          problems.length
            ? t("workflows.problems", { count: problems.length })
            : t("workflows.checklist.empty")
        }
        className={cx(
          "inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-control px-2.5 text-sm font-medium tabular-nums hover:bg-foreground/6",
          problems.length ? "text-warning" : "text-muted",
        )}
      >
        {problems.length ? (
          <>
            <TriangleAlert size={16} aria-hidden="true" />
            {problems.length}
          </>
        ) : (
          <ListChecks size={16} aria-hidden="true" />
        )}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner align="end" sideOffset={6} className="z-50">
          <Popover.Popup className="flex max-h-[70vh] w-96 max-w-[calc(100vw-1.5rem)] flex-col gap-2 overflow-y-auto rounded-panel border border-border bg-surface p-3 shadow-lg outline-hidden">
            <Popover.Title className="text-sm font-semibold">
              {t("workflows.checklist.title")}
              {problems.length ? ` (${problems.length})` : null}
            </Popover.Title>
            {problems.length === 0 ? (
              <p className="text-sm text-muted">{t("workflows.checklist.empty")}</p>
            ) : (
              <>
                <Popover.Description className="text-xs text-muted">
                  {t("workflows.checklist.hint")}
                </Popover.Description>
                <ul className="flex flex-col gap-1">
                  {problems.map((problem) => (
                    <li key={`${problem.code}|${problem.node}|${problem.setting}`}>
                      <button
                        type="button"
                        disabled={!problem.node}
                        onClick={() => {
                          if (!problem.node) return;
                          onSelect(problem.node);
                          onOpenChange(false);
                        }}
                        className="flex w-full cursor-pointer flex-col items-start gap-0.5 rounded-control px-2 py-1.5 text-left hover:bg-foreground/6 disabled:cursor-default"
                      >
                        <span className="text-sm font-medium">{titleOf(problem.node)}</span>
                        <span className="text-xs text-muted">
                          {text.setting(problem) ? `${text.setting(problem)}: ` : null}
                          {text.message(problem)}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
