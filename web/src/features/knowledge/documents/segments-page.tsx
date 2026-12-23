"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type SegmentResponse, useApiErrorText } from "@/shared/api";
import { BackButton, Button, CheckboxField, cx, FormError, Panel, Skeleton } from "@/shared/ui";

import { ChunkHeading } from "../chunk-heading";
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
      title={
        <span className="inline-flex items-center gap-2.5">
          <BackButton href={`/knowledge/${kbId}`} label={t("knowledge.segments.back")} />
          <span>{doc.data ? doc.data.name : <Skeleton className="h-6 w-48" />}</span>
        </span>
      }
      description={
        segments.data ? (
          t("knowledge.segments.summary", { total })
        ) : (
          <Skeleton className="h-4 w-28" />
        )
      }
      actions={
        doc.data ? (
          <DocumentStatusBadge status={doc.data.status} progress={doc.data.progress} />
        ) : null
      }
    >
      <FormError>{segments.isError ? errorText(segments.error) : null}</FormError>
      {!segments.data && !segments.isError ? (
        <SegmentsSkeleton label={t("common.loading")} />
      ) : null}
      {total === 0 && segments.isSuccess ? (
        <p className="text-sm text-muted">{t("knowledge.segments.empty")}</p>
      ) : null}
      {segments.data?.items.length ? (
        <ol className="flex flex-col gap-2">
          {segments.data.items.map((segment) => (
            <SegmentItem key={segment.id} kbId={kbId} docId={docId} segment={segment} />
          ))}
        </ol>
      ) : null}
      <Pager offset={offset} total={total} onOffsetChange={setOffset} />
    </Panel>
  );
}

function SegmentsSkeleton({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="flex flex-col gap-2">
      {[0, 1, 2].map((index) => (
        <div key={index} className="flex flex-col gap-2 rounded-control border border-border p-3">
          <div className="flex items-center justify-between gap-2">
            <Skeleton className="h-3.5 w-36" />
            <Skeleton className="h-4 w-16" />
          </div>
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-4/5" />
        </div>
      ))}
    </div>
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
        <CheckboxField
          className="text-xs text-muted hover:text-foreground"
          label={t("knowledge.documents.enabled")}
          checked={segment.enabled}
          disabled={toggle.isPending}
          onCheckedChange={(checked) =>
            toggle.mutate({
              path: { kb_id: kbId, doc_id: docId, segment_id: segment.id },
              body: { enabled: checked },
            })
          }
        />
      </div>
      <ChunkHeading heading={segment.heading} />
      <p className="whitespace-pre-wrap">{segment.content}</p>
      {toggle.isError ? <p className="text-xs text-danger">{errorText(toggle.error)}</p> : null}
    </li>
  );
}
