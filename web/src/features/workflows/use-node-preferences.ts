"use client";

import { useState } from "react";

import { type NodeKind, STARTER_SETTINGS } from "./graph";

/** A short list of step kinds (recent, favorites) this browser remembers for an account. */
export function useNodePreferences(key: string) {
  const [kinds, update] = useState<NodeKind[]>(() => {
    try {
      const saved: unknown = JSON.parse(localStorage.getItem("workflow." + key) ?? "[]");
      return Array.isArray(saved)
        ? saved.filter((kind) => Object.hasOwn(STARTER_SETTINGS, kind))
        : [];
    } catch {
      return [];
    }
  });
  function save(next: NodeKind[]) {
    update(next);
    try {
      localStorage.setItem("workflow." + key, JSON.stringify(next));
    } catch {
      // Private browsing may disable storage.
    }
  }
  return [kinds, save] as const;
}
