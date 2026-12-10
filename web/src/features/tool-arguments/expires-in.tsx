"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { useFormat } from "@/shared/i18n";

const TICK_MS = 30_000;

/** "Expires in 23 hours", kept current. `role="timer"` keeps it out of live announcements. */
export function ExpiresIn({ at }: { at: string }) {
  const { t } = useTranslation();
  const format = useFormat();
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), TICK_MS);
    return () => clearInterval(timer);
  }, []);

  const left = new Date(at).getTime() - now;
  return (
    <span role="timer" className="text-xs text-muted" title={format.dateTime(at)}>
      {left > 0
        ? t("toolArguments.expires", { when: format.relative(left) })
        : t("toolArguments.expired")}
    </span>
  );
}
