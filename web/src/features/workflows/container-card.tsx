"use client";

import { type NodeProps, NodeResizer, useNodes, useUpdateNodeInternals } from "@xyflow/react";
import { Plus } from "lucide-react";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import { useCanvasView } from "./canvas-context";
import { type FlowNode, isContainer } from "./graph";
import {
  CardToolbar,
  cardStatus,
  ICONS,
  InputHandles,
  NodeCard,
  OutputHandles,
  StatusIcon,
  useSummaryWords,
} from "./node-card";
import { CARD_SIZE, cardSize } from "./node-size";
import { summaryOf } from "./node-summary";

/** A step on the canvas: a card, or a frame around other steps. */
export function StepNode(props: NodeProps<FlowNode>) {
  return isContainer(props.data.node) ? <ContainerCard {...props} /> : <NodeCard {...props} />;
}

const MIN_SIZE = { minWidth: 240, minHeight: 220 };

/** A step that repeats others: a frame with its title on top and its steps inside. */
function ContainerCard({ id, data, selected, width, height }: NodeProps<FlowNode>) {
  const { t } = useTranslation();
  const words = useSummaryWords();
  const { steps, actions } = useCanvasView();
  const empty = !useNodes().some((other) => other.parentId === id);
  const node = data.node;
  const step = steps.get(id) ?? {};
  const status = cardStatus(step);
  const size = cardSize(node);
  const summary = summaryOf(node, words);
  const Icon = ICONS[node.type];
  // The frame also changes size when its steps do. Connections follow only once its ports are measured again.
  // Not on the first render: that would fit the view before the other steps are measured.
  const measureAgain = useUpdateNodeInternals();
  const measured = useRef(`${width}x${height}`);
  useEffect(() => {
    const now = `${width}x${height}`;
    if (measured.current === now) return;
    measured.current = now;
    measureAgain(id);
  }, [measureAgain, id, width, height]);
  return (
    <div
      data-kind={node.type}
      data-container="true"
      data-status={status}
      data-selected={selected || undefined}
      data-disabled={node.disabled || undefined}
      style={{ width: width ?? size.width, height: height ?? size.height }}
      className="wf-node group/node relative"
    >
      <div className="wf-card absolute inset-0" />
      <NodeResizer
        isVisible={selected && actions !== undefined}
        {...MIN_SIZE}
        onResizeEnd={actions?.settle}
      />
      <InputHandles ports={["in"]} />
      <div className="absolute inset-x-0 top-0 flex h-12 items-center gap-2 pr-9 pl-3">
        <span className="wf-node-icon shrink-0">
          <Icon size={20} aria-hidden="true" />
        </span>
        <span className="shrink-0 text-sm font-semibold">
          {node.title || t(`workflows.nodes.${node.type}`)}
          {node.disabled ? (
            <span className="font-normal text-muted"> ({t("workflows.canvas.off")})</span>
          ) : null}
        </span>
        <span className="min-w-0 truncate text-xs text-muted">
          {[node.title ? t(`workflows.nodes.${node.type}`) : null, summary]
            .filter(Boolean)
            .join(" · ")}
        </span>
      </div>
      <StatusIcon status={status} elapsedMs={step.elapsedMs} />
      {empty ? (
        <div className="absolute inset-x-0 top-12 bottom-0 flex items-center justify-center">
          {actions ? (
            <button
              type="button"
              onClick={(event) => {
                event.stopPropagation();
                actions.addInside(id);
              }}
              className="nodrag nopan flex cursor-pointer flex-col items-center gap-2 text-sm font-medium text-muted hover:text-foreground"
            >
              <span
                style={{ width: CARD_SIZE, height: CARD_SIZE }}
                className="flex items-center justify-center rounded-panel border-2 border-dashed border-border bg-surface hover:border-primary hover:text-primary"
              >
                <Plus size={28} strokeWidth={1.5} aria-hidden="true" />
              </span>
              {t("workflows.canvas.addInside")}
            </button>
          ) : null}
        </div>
      ) : null}
      <OutputHandles node={node} append={actions?.append} />
      {actions ? <CardToolbar step={node} selected={selected} actions={actions} /> : null}
    </div>
  );
}
