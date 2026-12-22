import type { Package } from "@/shared/api";
import type { TemplateId } from "./templates";

type Settings = Record<string, unknown>;
type Step = [type: string, settings: Settings];

function graph(steps: Step[]) {
  const nodes = steps.map(([type, settings], index) => ({
    key: type,
    type,
    settings,
    version: 1,
    position: { x: index * 320, y: 0 },
  }));
  const edges = nodes.slice(0, -1).flatMap(({ key }, index) => {
    const handles: Record<string, string[]> = {
      ask: ["approved", "rejected"],
      condition: ["true", "false"],
    };
    return (handles[key] ?? ["out"]).map((handle, i) => ({
      source: key,
      target: i === 0 ? (nodes[index + 1]?.key ?? "end") : "end",
      handle,
      target_port: "in",
    }));
  });
  return { version: 1, nodes, edges };
}

export function workflowTemplate(id: TemplateId, name: string): Package | undefined {
  const schedule: Step = ["start", { schedule: { cron: "0 8 * * *", timezone: "UTC" } }];
  const webhook: Step = ["start", { webhook: true }];
  const send = (message: string): Step => [
    "send",
    { connection_id: "slot_1", chat: "slot_2", message, format: "plain" },
  ];
  const end: Step = ["end", { outputs: [] }];
  const approval = (message: string): Step => [
    "ask",
    { kind: "approval", wait_hours: 24, message },
  ];
  const check = (right: string): Step => [
    "condition",
    { rules: [{ left: "{{llm.text}}", operator: "equals", right }] },
  ];
  const dependencies: Package["dependencies"] = [
    { alias: "slot_1", kind: "connection_id", channel: "telegram" },
    { alias: "slot_2", kind: "chat" },
  ];
  const bundle = (...steps: Step[]) => ({
    format_version: 1,
    name,
    dependencies,
    graph: graph([...steps, end]),
  });
  switch (id) {
    case "morningDigest":
      return bundle(
        schedule,
        ["http_request", { url: "https://example.com/news", method: "GET", response: "text" }],
        [
          "llm",
          { instructions: "Summarize the supplied articles.", message: "{{http_request.items}}" },
        ],
        approval("{{llm.text}}"),
        send("{{llm.text}}"),
      );
    case "contactTriage":
      return bundle(
        webhook,
        [
          "llm",
          {
            instructions: "Reply with exactly one of lead, support, spam.",
            message: "{{start.body}}",
          },
        ],
        check("lead"),
        send("{{start.body}}"),
      );
    case "reviewReplies":
      dependencies.push({ alias: "slot_3", kind: "agent_id" });
      return bundle(
        webhook,
        [
          "for_each",
          {
            list: "{{start.body.reviews}}",
            step: {
              type: "agent",
              settings: { mode: "use", agent_id: "slot_3", message: "{{item}}" },
            },
          },
        ],
        approval("{{for_each.results}}"),
        send("{{for_each.results}}"),
      );
    case "priceWatch":
      dependencies.push({ alias: "slot_3", kind: "tool" });
      dependencies.push({ alias: "slot_4", kind: "table_id" });
      return bundle(
        schedule,
        ["data_table", { operation: "search", table_id: "slot_4", schema_version: 1 }],
        [
          "for_each",
          {
            list: "{{data_table.items}}",
            step: {
              type: "tool",
              settings: { tool: "slot_3", arguments: { url: "{{item.json.url}}" } },
            },
          },
        ],
        [
          "llm",
          {
            instructions: "Compare prices to your configured baseline. Reply changed or same.",
            message: "{{for_each.results}}",
          },
        ],
        check("changed"),
        send("{{for_each.results}}"),
      );
    default:
      return undefined;
  }
}
