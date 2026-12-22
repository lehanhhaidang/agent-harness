import { type GraphNode, handlesOf, inputsOf } from "./graph";

/** A step card is a square on the 20 px grid; its title and summary sit below it. */
export const CARD_SIZE = 100;
/** Distance between the left edges of two connected steps. */
export const STEP_X = 220;
/** Distance between two branches, title and summary included. */
export const STEP_Y = 180;
export const CARD_LABEL_HEIGHT = 64;
const PORT_GAP = 40;

/** The card grows with its ports so branches never crowd each other. */
export function cardSize(node: GraphNode): { width: number; height: number } {
  const ports = Math.max(inputsOf(node).length, handlesOf(node).length);
  return { width: CARD_SIZE, height: CARD_SIZE + Math.max(0, ports - 2) * PORT_GAP };
}
