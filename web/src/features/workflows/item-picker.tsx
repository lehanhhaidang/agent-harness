"use client";

import { useTranslation } from "react-i18next";

import type { WorkflowNodeStateResponse } from "@/shared/api";
import { CompactSelect } from "@/shared/ui";

import { passOf } from "./canvas-run";
import type { Graph } from "./graph";

type Props = {
  graph: Graph;
  /** Every run of one step inside a container. */
  runs: readonly WorkflowNodeStateResponse[];
  value: string;
  onChange: (key: string) => void;
  className?: string;
};

/** Which item or round of a container to look at; nothing for a step that ran once. */
export function ItemPicker({ graph, runs, value, onChange, className }: Props) {
  const { t } = useTranslation();
  const pass = passOf(value);
  if (!pass || runs.length < 2) return null;
  const rounds = graph.nodes.find((node) => node.key === pass.container)?.type === "loop";
  return (
    <CompactSelect
      className={className}
      label={t(rounds ? "workflows.canvas.round" : "workflows.canvas.item")}
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      {runs.map((run) => {
        const number = passOf(run.key)?.number ?? 0;
        return (
          <option key={run.key} value={run.key}>
            {rounds
              ? t("workflows.canvas.roundNumber", { number })
              : t("workflows.canvas.itemNumber", { number: number + 1 })}
            {" · "}
            {t(`workflows.states.${run.status}`)}
          </option>
        );
      })}
    </CompactSelect>
  );
}
