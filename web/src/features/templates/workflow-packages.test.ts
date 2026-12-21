import { describe, expect, it } from "vitest";
import { templatesOf } from "./templates";
import { workflowTemplate } from "./workflow-packages";

describe("workflow packages", () => {
  it.each(templatesOf("workflow"))("keeps $id edits local to the imported copy", ({ id }) => {
    const first = workflowTemplate(id, id)!;
    const second = workflowTemplate(id, id)!;
    expect(first.format_version).toBe(1);
    const nodes = first.graph.nodes as { key: string; version: number }[];
    const keys = new Set(nodes.map((n) => n.key));
    expect(keys.size).toBe(nodes.length);
    expect(nodes.every((n) => n.version === 1)).toBe(true);
    for (const edge of first.graph.edges as { source: string; target: string }[]) {
      expect(keys.has(edge.source) && keys.has(edge.target)).toBe(true);
    }
    for (const dependency of first.dependencies) {
      expect(JSON.stringify(first.graph)).toContain(dependency.alias);
    }
    nodes.pop();
    expect(second.graph.nodes).toHaveLength(keys.size);
  });
  it.each(templatesOf("agent"))("leaves $id outside the workflow importer", ({ id }) => {
    expect(workflowTemplate(id, id)).toBeUndefined();
  });
});
