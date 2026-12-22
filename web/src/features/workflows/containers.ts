import type { Edge } from "@xyflow/react";

import { fitsInside, type FlowNode, isContainer, type NodeKind } from "./graph";
import type { Canvas } from "./graph-store";
import { blockSize, cardSize, INSIDE } from "./node-size";

type XY = { x: number; y: number };

const insideOf = (nodes: readonly FlowNode[], key: string) =>
  nodes.filter((item) => item.parentId === key);

/** Where the step is on the canvas; `position` of a step in a container counts from that container. */
export function placeOf(nodes: readonly FlowNode[], item: FlowNode): XY {
  const box = nodes.find((other) => other.id === item.parentId)?.position ?? { x: 0, y: 0 };
  return { x: item.position.x + box.x, y: item.position.y + box.y };
}

/** The container under a point of the canvas, when it can hold a step of this kind. */
export function containerAt(
  nodes: readonly FlowNode[],
  at: XY,
  kind?: NodeKind,
): FlowNode | undefined {
  if (kind && !fitsInside(kind)) return undefined;
  return nodes.findLast((item) => {
    if (!isContainer(item.data.node)) return false;
    const { width, height } = sizeOf(item);
    const { x, y } = item.position;
    return at.x >= x && at.x <= x + width && at.y >= y && at.y <= y + height;
  });
}

function sizeOf(item: FlowNode) {
  const { width, height } = cardSize(item.data.node);
  return { width: item.width ?? width, height: item.height ?? height };
}

/** Lists containers before their steps, keeps those steps below the header, and makes room for all of them. */
export function fitContainers(nodes: readonly FlowNode[]): FlowNode[] {
  let all = [...nodes.filter((item) => !item.parentId), ...nodes.filter((item) => item.parentId)];
  for (const container of all.filter((item) => isContainer(item.data.node))) {
    const steps = insideOf(all, container.id);
    if (!steps.length) continue;
    const right = Math.max(0, INSIDE.left - Math.min(...steps.map((item) => item.position.x)));
    const down = Math.max(0, INSIDE.top - Math.min(...steps.map((item) => item.position.y)));
    const old = sizeOf(container);
    const width = Math.max(
      old.width,
      ...steps.map(
        (item) => item.position.x + right + blockSize(item.data.node).width + INSIDE.right,
      ),
    );
    const height = Math.max(
      old.height,
      ...steps.map(
        (item) => item.position.y + down + blockSize(item.data.node).height + INSIDE.bottom,
      ),
    );
    if (!right && !down && width === old.width && height === old.height) continue;
    const edge = container.position.x + old.width;
    all = all.map((item) => {
      const { x, y } = item.position;
      if (item.id === container.id) return { ...item, width, height };
      if (item.parentId === container.id)
        return right || down ? { ...item, position: { x: x + right, y: y + down } } : item;
      // What comes after the container keeps its distance.
      const moves = !item.parentId && x >= edge && width > old.width;
      return moves ? { ...item, position: { x: x + width - old.width, y } } : item;
    });
  }
  return all;
}

/** Drops the connections that would lead in or out of a container. */
export function withinContainers(nodes: readonly FlowNode[], edges: Edge[]): Edge[] {
  const parents = new Map(nodes.map((item) => [item.id, item.parentId]));
  const kept = edges.filter((edge) => parents.get(edge.source) === parents.get(edge.target));
  return kept.length === edges.length ? edges : kept;
}

/**
 * After a drag: a step dropped on a container goes in, and one dropped outside its container comes out. A step that
 * changes sides leaves its connections to the other side behind. Null when no step changed sides.
 */
export function rehomed(canvas: Canvas, moved: ReadonlySet<string>): Partial<Canvas> | null {
  const homes = new Map<string, FlowNode | undefined>();
  for (const item of canvas.nodes) {
    if (!moved.has(item.id) || (item.parentId && moved.has(item.parentId))) continue;
    const { x, y } = placeOf(canvas.nodes, item);
    const { width, height } = cardSize(item.data.node);
    const home = containerAt(
      canvas.nodes,
      { x: x + width / 2, y: y + height / 2 },
      item.data.node.type,
    );
    if (home?.id !== item.parentId) homes.set(item.id, home);
  }
  if (!homes.size) return null;
  const nodes = canvas.nodes.map((item) => {
    if (!homes.has(item.id)) return item;
    const home = homes.get(item.id);
    const at = placeOf(canvas.nodes, item);
    const from = home?.position ?? { x: 0, y: 0 };
    const { parentId: _, ...rest } = item;
    const { parent: __, ...node } = item.data.node;
    return {
      ...rest,
      position: { x: at.x - from.x, y: at.y - from.y },
      ...(home ? { parentId: home.id } : {}),
      data: { node: home ? { ...node, parent: home.id } : node },
    };
  });
  return { nodes: fitContainers(nodes), edges: withinContainers(nodes, canvas.edges) };
}

/** These steps and the ones inside the containers among them. */
export function withInside(
  nodes: readonly { key: string; parent?: string | null }[],
  keys: ReadonlySet<string>,
): Set<string> {
  return new Set([
    ...keys,
    ...nodes.filter((node) => node.parent && keys.has(node.parent)).map((node) => node.key),
  ]);
}
