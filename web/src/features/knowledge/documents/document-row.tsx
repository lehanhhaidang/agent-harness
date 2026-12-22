"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

import { type DocumentResponse, type KnowledgeBaseResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { Button, Checkbox, ConfirmButton } from "@/shared/ui";

import { DocumentStatusBadge } from "../document-status-badge";
import { ACTIVE_DOCUMENT_STATUSES } from "../knowledge-constants";
import {
  useCancelDocument,
  useDeleteDocument,
  useReindexDocument,
  useSetDocumentEnabled,
} from "../knowledge-queries";
import { DocumentPropertiesDialog } from "../properties/document-properties-dialog";

/** One document: status (with its error and warnings), size, and its actions. */
export function DocumentRow({
  kb,
  doc,
  selection,
}: {
  kb: KnowledgeBaseResponse;
  doc: DocumentResponse;
  /** Set when documents can be selected to change them together. */
  selection?: { checked: boolean; onChange: (checked: boolean) => void };
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const format = useFormat();
  const enable = useSetDocumentEnabled(kb.id);
  const ids = { path: { kb_id: kb.id, doc_id: doc.id } };
  const properties = kb.property_fields
    .filter((field) => doc.properties[field.name] !== undefined)
    .map((field) => `${field.name}: ${doc.properties[field.name]}`);

  return (
    <tr className="border-t border-border align-top transition-colors hover:bg-foreground/4">
      {selection ? (
        <td className="py-2.5 pr-3">
          <Checkbox
            aria-label={t("knowledge.properties.select", { name: doc.name })}
            checked={selection.checked}
            onCheckedChange={selection.onChange}
          />
        </td>
      ) : null}
      <td className="py-2.5 pr-3">
        <Link
          href={`/knowledge/${kb.id}/documents/${doc.id}`}
          className="font-medium break-words text-foreground transition-colors hover:text-primary"
        >
          {doc.name}
        </Link>
        {properties.length > 0 ? (
          <p className="text-xs break-words text-muted">{properties.join(" · ")}</p>
        ) : null}
        {doc.warnings.map((warning) => (
          <p key={warning} className="text-xs text-muted">
            {t(`knowledge.warnings.${warning}`, { defaultValue: warning })}
          </p>
        ))}
        {enable.isError ? <p className="text-xs text-danger">{errorText(enable.error)}</p> : null}
      </td>
      <td className="py-2 pr-3">
        <DocumentStatusBadge status={doc.status} progress={doc.progress} />
        {doc.error ? <p className="mt-1 max-w-xs text-xs text-danger">{doc.error}</p> : null}
      </td>
      <td className="py-2 pr-3 text-muted tabular-nums whitespace-nowrap">
        {format.bytes(doc.size_bytes)}
        <br />
        {t("knowledge.documents.chunks", { count: doc.segment_count })}
      </td>
      <td className="py-2 pr-3 whitespace-nowrap">
        <Checkbox
          aria-label={t("knowledge.documents.enabledFor", { name: doc.name })}
          checked={doc.enabled}
          disabled={enable.isPending}
          onCheckedChange={(checked) => enable.mutate({ ...ids, body: { enabled: checked } })}
        />
      </td>
      <td className="py-2">
        <DocumentActions kb={kb} doc={doc} />
      </td>
    </tr>
  );
}

function startActionKey(
  status: DocumentResponse["status"],
): "knowledge.documents.indexNow" | "knowledge.documents.resume" | "knowledge.documents.reindex" {
  if (status === "pending") return "knowledge.documents.indexNow";
  if (status === "cancelled") return "knowledge.documents.resume";
  return "knowledge.documents.reindex";
}

/** Stop an active indexing job, start/resume/re-index, or delete; each owns its request. */
function DocumentActions({ kb, doc }: { kb: KnowledgeBaseResponse; doc: DocumentResponse }) {
  const kbId = kb.id;
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const reindex = useReindexDocument(kbId);
  const cancel = useCancelDocument(kbId);
  const remove = useDeleteDocument(kbId);
  const ids = { path: { kb_id: kbId, doc_id: doc.id } };
  const isActive = ACTIVE_DOCUMENT_STATUSES.has(doc.status);
  const failure = cancel.error ?? reindex.error ?? remove.error;
  const startLabel = t(startActionKey(doc.status));

  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex gap-2 whitespace-nowrap">
        {kb.property_fields.length > 0 ? (
          <DocumentPropertiesDialog kb={kb} documents={[doc]} />
        ) : null}
        {isActive ? (
          <Button variant="danger" disabled={cancel.isPending} onClick={() => cancel.mutate(ids)}>
            {t("knowledge.documents.stop")}
          </Button>
        ) : (
          <Button
            variant="secondary"
            disabled={reindex.isPending}
            onClick={() => reindex.mutate(ids)}
          >
            {startLabel}
          </Button>
        )}
        <ConfirmButton
          title={t("knowledge.documents.deleteTitle", { name: doc.name })}
          description={t("knowledge.documents.deleteHint")}
          confirmLabel={t("common.delete")}
          cancelLabel={t("common.cancel")}
          onConfirm={() => remove.mutate(ids)}
        >
          {t("common.delete")}
        </ConfirmButton>
      </div>
      {failure ? (
        <p className="max-w-xs text-right text-xs text-danger">{errorText(failure)}</p>
      ) : null}
    </div>
  );
}
