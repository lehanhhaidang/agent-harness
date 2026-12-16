"use client";

import { createContext, useContext } from "react";

/**
 * One setting's problem as its field shows it. `message` is null while there is none to show: the setting is
 * valid, or the admin has not left the field yet and has not tried to publish ("reward early, punish late").
 */
export type FieldIssue = { setting: string; message: string | null };

/** Marks a setting as left, so its problem may show. Fields that commit on choice (selects) call it at once. */
export const LeaveSettingContext = createContext<(setting: string) => void>(() => undefined);

export function useLeaveSetting() {
  return useContext(LeaveSettingContext);
}
