import type { NodeRunStatus, WorkflowRunStatus } from "@/shared/api";
import type { BadgeTone } from "@/shared/ui";

/** The badge color of a run's status, and of a step's. */
export const RUN_TONES: Record<WorkflowRunStatus | NodeRunStatus, BadgeTone> = {
  succeeded: "success",
  failed: "danger",
  waiting: "warning",
  running: "warning",
  queued: "neutral",
  stopped: "neutral",
  skipped: "neutral",
};
