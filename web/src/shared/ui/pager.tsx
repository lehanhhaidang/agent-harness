"use client";

import { useTranslation } from "react-i18next";

import { Button } from "./button";

export type PagerProps = {
  offset: number;
  total: number;
  pageSize: number;
  onOffsetChange: (offset: number) => void;
};

/** Previous and next buttons around "21–40 of 75"; nothing when everything fits on one page. */
export function Pager({ offset, total, pageSize, onOffsetChange }: PagerProps) {
  const { t } = useTranslation();
  if (total <= pageSize) return null;
  return (
    <div className="flex items-center justify-between text-sm">
      <Button
        variant="secondary"
        disabled={offset === 0}
        onClick={() => onOffsetChange(Math.max(0, offset - pageSize))}
      >
        {t("common.pager.previous")}
      </Button>
      <span className="text-muted">
        {t("common.pager.range", {
          from: offset + 1,
          to: Math.min(offset + pageSize, total),
          total,
        })}
      </span>
      <Button
        variant="secondary"
        disabled={offset + pageSize >= total}
        onClick={() => onOffsetChange(offset + pageSize)}
      >
        {t("common.pager.next")}
      </Button>
    </div>
  );
}
