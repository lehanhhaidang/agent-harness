import { CalendarClock, type LucideIcon, MousePointerClick, Webhook } from "lucide-react";

import type { Graph } from "./graph";

export type TriggerKind = "manual" | "schedule" | "webhook";

/** Every morning at 8, in the admin's own time zone. */
export function defaultSchedule() {
  return {
    cron: "0 8 * * *",
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    missed: "once",
    skip_if_running: true,
  };
}

/** The ways a workflow can start. Each is the Start step with one setting already on. */
export const TRIGGERS: {
  kind: TriggerKind;
  icon: LucideIcon;
  settings: () => Record<string, unknown>;
}[] = [
  { kind: "manual", icon: MousePointerClick, settings: () => ({}) },
  { kind: "schedule", icon: CalendarClock, settings: () => ({ schedule: defaultSchedule() }) },
  { kind: "webhook", icon: Webhook, settings: () => ({ webhook: true }) },
];

export function hasTrigger(graph: Pick<Graph, "nodes">) {
  return graph.nodes.some((node) => node.type === "start");
}
