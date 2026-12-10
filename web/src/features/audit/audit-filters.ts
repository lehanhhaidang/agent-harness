import type { AuditAction, AuditActor } from "@/shared/api";

export type AuditFilters = {
  app_id?: string;
  tool?: string;
  actor?: AuditActor;
  action?: AuditAction;
  since?: string;
  until?: string;
};

/** A day picked in the browser as the moment it starts there, or the moment it ends. */
export function dayStart(day: string): string | undefined {
  return day ? new Date(`${day}T00:00:00`).toISOString() : undefined;
}

export function dayEnd(day: string): string | undefined {
  if (!day) return undefined;
  const next = new Date(`${day}T00:00:00`);
  next.setDate(next.getDate() + 1);
  return next.toISOString();
}

/** The address of the CSV with the same filters; the browser downloads it with the session cookie. */
export function exportHref(filters: AuditFilters): string {
  const query = new URLSearchParams(
    Object.entries(filters).filter((entry): entry is [string, string] => Boolean(entry[1])),
  );
  const text = query.toString();
  return `/console/api/audit-events/export${text ? `?${text}` : ""}`;
}
