import { getViewportForBounds, type Viewport } from "@xyflow/react";

import type { Graph } from "./graph";
import { blockSize, cardSize } from "./node-size";

/** React Flow reads a bare number as pixels, so the padding names its unit. */
export const FIT_PADDING = "8.3%";
/** Below this, a card's title is too small to read. */
export const OPENING_MIN_ZOOM = 0.75;
/** As far out as the canvas goes, so that "Fit view" can show a long workflow whole. */
export const MIN_ZOOM = 0.1;
const START_MARGIN = 80;

/**
 * Where the canvas opens: the whole graph when it is readable at that size, otherwise a readable zoom that starts
 * from the Start step. "Fit view" still shows everything.
 */
export function openingViewport(
  graph: Graph,
  { width, height }: { width: number; height: number },
): Viewport {
  const start = graph.nodes.find((node) => node.type === "start") ?? graph.nodes[0];
  if (!start) return { x: 0, y: 0, zoom: 1 };
  const boxes = graph.nodes
    .filter((node) => !node.parent)
    .map((node) => ({ ...node.position, ...blockSize(node) }));
  const left = Math.min(...boxes.map((box) => box.x));
  const top = Math.min(...boxes.map((box) => box.y));
  const right = Math.max(...boxes.map((box) => box.x + box.width));
  const bottom = Math.max(...boxes.map((box) => box.y + box.height));
  const bounds = { x: left, y: top, width: right - left, height: bottom - top };
  const fitted = getViewportForBounds(bounds, width, height, MIN_ZOOM, 1, FIT_PADDING);
  if (fitted.zoom >= OPENING_MIN_ZOOM) return fitted;
  const zoom = OPENING_MIN_ZOOM;
  const margin = Math.min(START_MARGIN, width / 4);
  return {
    x: margin - start.position.x * zoom,
    y: height / 2 - (start.position.y + cardSize(start).height / 2) * zoom,
    zoom,
  };
}
