import {
  Bot,
  CalendarClock,
  ClipboardList,
  FlaskConical,
  KeyRound,
  type LucideIcon,
  MousePointerClick,
  Plug,
  TriangleAlert,
  Webhook,
} from "lucide-react";

import type { RunTrigger } from "@/shared/api";

import type { Graph } from "./graph";

export type TriggerKind = "manual" | "schedule" | "webhook" | "form";

export const TRIGGER_ICONS: Record<RunTrigger, LucideIcon> = {
  manual: MousePointerClick,
  test: FlaskConical,
  schedule: CalendarClock,
  webhook: Webhook,
  form: ClipboardList,
  agent: Bot,
  api: KeyRound,
  mcp: Plug,
  error: TriangleAlert,
};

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
  { kind: "manual", icon: TRIGGER_ICONS.manual, settings: () => ({}) },
  {
    kind: "schedule",
    icon: TRIGGER_ICONS.schedule,
    settings: () => ({ schedule: defaultSchedule() }),
  },
  { kind: "webhook", icon: TRIGGER_ICONS.webhook, settings: () => ({ webhook: true }) },
  {
    kind: "form",
    icon: TRIGGER_ICONS.form,
    // A form with nothing to fill in cannot be published, so it starts with one field.
    settings: () => ({
      form: {},
      inputs: { type: "object", properties: { field_1: { type: "string" } } },
    }),
  },
];

export function hasTrigger(graph: Pick<Graph, "nodes">) {
  return graph.nodes.some((node) => node.type === "start");
}
