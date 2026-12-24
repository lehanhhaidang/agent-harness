import type { RetrievedSource } from "@/shared/api";

/** The parts of a Markdown syntax tree this file reads (mdast). */
type Node = {
  type: string;
  value?: string;
  children?: Node[];
  data?: { hName: string; hProperties: Record<string, string> };
};

export const CITATION_TAG = "cite";

/**
 * A remark plugin that turns `[1]` into a `<cite data-source="1">` element, for the numbers in `numbers` only. Code
 * and links are left alone: `rows[1]` in a code block is not a citation.
 */
export function citationPlugin(numbers: ReadonlySet<number>) {
  return () => (tree: Node) => {
    if (numbers.size) replaceIn(tree, numbers);
  };
}

function replaceIn(node: Node, numbers: ReadonlySet<number>) {
  if (!node.children || node.type === "link" || node.type === "linkReference") return;
  node.children = node.children.flatMap((child) => {
    if (child.type === "text") return split(child.value ?? "", numbers);
    replaceIn(child, numbers);
    return [child];
  });
}

function split(text: string, numbers: ReadonlySet<number>): Node[] {
  const nodes: Node[] = [];
  let from = 0;
  for (const match of text.matchAll(/\s*\[(\d{1,3})\]/g)) {
    const number = Number(match[1]);
    if (!numbers.has(number)) continue;
    if (match.index > from) nodes.push({ type: "text", value: text.slice(from, match.index) });
    nodes.push({
      type: "citation",
      children: [{ type: "text", value: String(number) }],
      data: { hName: CITATION_TAG, hProperties: { "data-source": String(number) } },
    });
    from = match.index + match[0].length;
  }
  if (from < text.length) nodes.push({ type: "text", value: text.slice(from) });
  return nodes;
}

/** The answer as plain text without its citations, for reuse where the sources do not go along. */
export function withoutCitations(answer: string, sources: readonly RetrievedSource[]): string {
  const numbers = new Set(sources.map((source) => source.position));
  return answer.replace(
    /```[\s\S]*?```|`[^`]*`|\s*\[(\d{1,3})\]/g,
    (found: string, number: string | undefined) =>
      number !== undefined && numbers.has(Number(number)) ? "" : found,
  );
}

export type DocumentSources = { key: string; name: string; sources: RetrievedSource[] };

/** Sources grouped by document, in the order the answer first cites them. */
export function byDocument(sources: RetrievedSource[]): DocumentSources[] {
  const groups = new Map<string, DocumentSources>();
  for (const source of sources) {
    const key = source.document_id ?? `${source.knowledge_base_id}:${source.document_name}`;
    const group = groups.get(key) ?? { key, name: source.document_name, sources: [] };
    group.sources.push(source);
    groups.set(key, group);
  }
  return [...groups.values()];
}
