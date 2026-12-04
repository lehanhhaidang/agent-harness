"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

import { type DocumentResponse, type KnowledgeBaseResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { Button, ConfirmButton } from "@/shared/ui";

import { DocumentStatusBadge } from "../document-status-badge";
import { useDeleteDocument, useReindexDocument, useSetDocumentEnabled } from "../knowledge-queries";
import { DocumentRolesDialog } from "./document-roles-dialog";

/** One document: status (with its error and warnings), size, who may read it, and its actions. */
export function DocumentRow({ kb, doc }: { kb: KnowledgeBaseResponse; doc: DocumentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const format = useFormat();
  const enable = useSetDocumentEnabled(kb.id);
  const ids = { path: { kb_id: kb.id, doc_id: doc.id } };

  return (
    <tr className="border-t border-border align-top">
      <td className="py-2 pr-2">
        <Link
          href={`/knowledge/${kb.id}/documents/${doc.id}`}
          className="font-medium text-primary hover:underline"
        >
          {doc.name}
        </Link>
        {doc.warnings.map((warning) => (
          <p key={warning} className="text-xs text-muted">
            {t(`knowledge.warnings.${warning}`, { defaultValue: warning })}
          </p>
        ))}
        {enable.isError ? <p className="text-xs text-danger">{errorText(enable.error)}</p> : null}
      </td>
      <td className="py-2 pr-2">
        <DocumentStatusBadge status={doc.status} />
        {doc.error ? <p className="mt-1 text-xs text-danger">{doc.error}</p> : null}
      </td>
      <td className="py-2 pr-2 text-muted">
        {format.bytes(doc.size_bytes)}
        <br />
        {t("knowledge.documents.chunks", { count: doc.segment_count })}
      </td>
      <td className="py-2 pr-2">
        <DocumentRolesDialog kb={kb} doc={doc} />
      </td>
      <td className="py-2 pr-2">
        <input
          type="checkbox"
          className="size-4 accent-primary"
          aria-label={t("knowledge.documents.enabledFor", { name: doc.name })}
          checked={doc.enabled}
          disabled={enable.isPending}
          onChange={(event) => enable.mutate({ ...ids, body: { enabled: event.target.checked } })}
        />
      </td>
      <td className="py-2">
        <DocumentActions kbId={kb.id} doc={doc} />
      </td>
    </tr>
  );
}

/** Index again or delete; each owns its request and shows its own error. */
function DocumentActions({ kbId, doc }: { kbId: string; doc: DocumentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const reindex = useReindexDocument(kbId);
  const remove = useDeleteDocument(kbId);
  const ids = { path: { kb_id: kbId, doc_id: doc.id } };
  const failure = reindex.error ?? remove.error;
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex gap-2">
        <Button
          variant="secondary"
          disabled={reindex.isPending}
          onClick={() => reindex.mutate(ids)}
        >
          {t("knowledge.documents.reindex")}
        </Button>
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
      {failure ? <p className="text-xs text-danger">{errorText(failure)}</p> : null}
    </div>
  );
}
