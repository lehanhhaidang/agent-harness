"use client";

import { usePathname } from "next/navigation";
import { useSyncExternalStore } from "react";

import { ROUTES } from "@/shared/routes";
import { SETUP_AGENT_CLOSED_KEY } from "@/shared/storage";

/** What the admin chose since the page loaded; null until they open or close the panel. */
let choice: boolean | null = null;
const listeners = new Set<() => void>();

function subscribe(onChange: () => void) {
  listeners.add(onChange);
  return () => listeners.delete(onChange);
}

function closedBefore(): boolean {
  try {
    return window.localStorage.getItem(SETUP_AGENT_CLOSED_KEY) === "true";
  } catch {
    return false;
  }
}

function setSetupAgentOpen(open: boolean) {
  choice = open;
  if (!open) {
    try {
      window.localStorage.setItem(SETUP_AGENT_CLOSED_KEY, "true");
    } catch {
      // Storage may be unavailable in private browsing.
    }
  }
  for (const listener of listeners) listener();
}

/** Back to the state of a fresh page load (tests). */
export function forgetSetupAgentChoice() {
  choice = null;
}

/**
 * Whether the Setup Agent's panel shows. Without a choice it stays closed, except that the welcome introduces
 * itself on the home page until the admin closes it once.
 */
export function useSetupAgentPanel(introduces: boolean) {
  const home = usePathname() === ROUTES.agents;
  const open = useSyncExternalStore(
    subscribe,
    () => choice ?? (introduces && home && !closedBefore()),
    () => false,
  );
  return { open, setOpen: setSetupAgentOpen };
}
