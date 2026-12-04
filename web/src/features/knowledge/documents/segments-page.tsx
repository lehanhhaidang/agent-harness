"use client";

import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type SegmentResponse, useApiErrorText } from "@/shared/api";
import { Button, cx, FormError, Panel } from "@/shared/ui";

import { DocumentStatusBadge } from "../document-status-badge";
import { useDocument, useSegments, useSetSegmentEnabled } from "../knowledge-queries";

const PAGE_SIZE = 20;

/** The chunks of one document, a page at a time. Children of parent-child bases are indented under their parent. */
export function SegmentsPage({ kbId, docId }: { kbId: string; docId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const doc = useDocument(kbId, docId);
  const [offset, setOffset] = useState(0);
  const segments = useSegments(kbId, docId, { offset, limit: PAGE_SIZE });
  const total = segments.data?.total ?? 0;

  return (
    <Panel
      title={doc.data?.name ?? t("common.loading")}
      description={t("knowledge.segments.summary", { total })}
      actions={
        <span className="flex items-center gap-3">
          {doc.data ? <DocumentStatusBadge status={doc.data.status} /> : null}
          <Link
            href={`/knowledge/${kbId}`}
            className="text-sm font-medium text-primary hover:underline"
          >
            {t("knowledge.segments.back")}
          </Link>
        </span>
      }
    >
      <FormError>{segments.isError ? errorText(segments.error) : null}</FormError>
      {total === 0 && segments.isSuccess ? (
        <p className="text-sm text-muted">{t("knowledge.segments.empty")}</p>
      ) : null}
      <ol className="flex flex-col gap-2">
        {segments.data?.items.map((segment) => (
          <SegmentItem key={segment.id} kbId={kbId} docId={docId} segment={segment} />
        ))}
      </ol>
      <Pager offset={offset} total={total} onOffsetChange={setOffset} />
    </Panel>
  );
}

/** Previous and next buttons around "21–40 of 75"; nothing when everything fits on one page. */
function Pager({
  offset,
  total,
  onOffsetChange,
}: {
  offset: number;
  total: number;
  onOffsetChange: (offset: number) => void;
}) {
  const { t } = useTranslation();
  if (total <= PAGE_SIZE) return null;
  return (
    <div className="flex items-center justify-between text-sm">
      <Button
        variant="secondary"
        disabled={offset === 0}
        onClick={() => onOffsetChange(Math.max(0, offset - PAGE_SIZE))}
      >
        {t("knowledge.segments.previous")}
      </Button>
      <span className="text-muted">
        {t("knowledge.segments.range", {
          from: offset + 1,
          to: Math.min(offset + PAGE_SIZE, total),
          total,
        })}
      </span>
      <Button
        variant="secondary"
        disabled={offset + PAGE_SIZE >= total}
        onClick={() => onOffsetChange(offset + PAGE_SIZE)}
      >
        {t("knowledge.segments.next")}
      </Button>
    </div>
  );
}

function SegmentItem({
  kbId,
  docId,
  segment,
}: {
  kbId: string;
  docId: string;
  segment: SegmentResponse;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toggle = useSetSegmentEnabled(kbId, docId);
  const child = segment.parent_id !== null;

  return (
    <li
      className={cx(
        "flex flex-col gap-1 rounded-control border border-border p-3 text-sm",
        child && "ml-6 bg-background",
        !segment.enabled && "opacity-60",
      )}
    >
      <div className="flex items-center justify-between gap-2 text-xs text-muted">
        <span>
          #{segment.position} · {t(child ? "knowledge.segments.child" : "knowledge.segments.chunk")}{" "}
          · {t("knowledge.segments.chars", { count: segment.char_count })}
        </span>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            className="size-4 accent-primary"
            checked={segment.enabled}
            disabled={toggle.isPending}
            onChange={(event) =>
              toggle.mutate({
                path: { kb_id: kbId, doc_id: docId, segment_id: segment.id },
                body: { enabled: event.target.checked },
              })
            }
          />
          {t("knowledge.documents.enabled")}
        </label>
      </div>
      <p className="whitespace-pre-wrap">{segment.content}</p>
      {toggle.isError ? <p className="text-xs text-danger">{errorText(toggle.error)}</p> : null}
    </li>
  );
}
