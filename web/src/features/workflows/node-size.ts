import { CONTAINER_SIZE, type GraphNode, handlesOf, inputsOf, isContainer } from "./graph";

/** A step card is a square on the 20 px grid; its title and summary sit below it. */
export const CARD_SIZE = 100;
/** Distance between the left edges of two connected steps. */
export const STEP_X = 220;
/** Distance between two branches, title, type and summary included. */
export const STEP_Y = 180;
export const CARD_LABEL_HEIGHT = 80;
const PORT_GAP = 40;
/** Room a container keeps around its steps; its title takes the top. */
export const INSIDE = { left: 60, top: 80, right: 90, bottom: 20 };

/** The card grows with its ports so branches never crowd each other. */
export function cardSize(node: GraphNode): { width: number; height: number } {
  if (isContainer(node)) return node.size ?? CONTAINER_SIZE;
  const ports = Math.max(inputsOf(node).length, handlesOf(node).length);
  return { width: CARD_SIZE, height: CARD_SIZE + Math.max(0, ports - 2) * PORT_GAP };
}

/** The room a step takes, with the title and summary below its card. A container has them inside. */
export function blockSize(node: GraphNode): { width: number; height: number } {
  const { width, height } = cardSize(node);
  return { width, height: isContainer(node) ? height : height + CARD_LABEL_HEIGHT };
}
