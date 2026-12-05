"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import {
  type EmbeddingBody,
  type KnowledgeBaseBody,
  type KnowledgeBaseResponse,
  type ReaderKind,
  type RetrievalMethod,
  useApiErrorText,
} from "@/shared/api";
import {
  FormError,
  Panel,
  PanelSkeleton,
  type SaveIndicatorState,
  TypeToConfirmButton,
  TypeToConfirmDialog,
  useSaveIndicator,
} from "@/shared/ui";

import { ExternalSourceFields } from "./external-source-fields";
import { InlineIndexingBanner } from "./inline-indexing-banner";
import {
  useDeleteKnowledgeBase,
  useKnowledgeBase,
  useUpdateKnowledgeBase,
} from "./knowledge-queries";
import {
  formatEmbeddingChoice,
  readExternalSettings,
  sameChunking,
  sameEmbedding,
  sameKnowledgeBody,
} from "./knowledge-settings-compare";
import {
  type ChunkMode,
  ChunkingFields,
  NameFields,
  readKnowledgeSettings,
  RetrievalFields,
} from "./knowledge-settings-fields";
import { RoleAccessPanel } from "./role-access-panel";
import { EmbeddingFields, ReaderFields } from "./source-fields";

type Section = "general" | "chunking" | "embedding" | "retrieval" | "external";

type PendingReindex = {
  section: "chunking" | "embedding";
  body: KnowledgeBaseBody;
  summary: string;
};

/** A knowledge base's settings, who may read it, live re-indexing status, and deleting it. */
export function KnowledgeSettingsPage({ kbId }: { kbId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const kb = useKnowledgeBase(kbId);

  if (kb.isError) return <FormError>{errorText(kb.error)}</FormError>;
  if (!kb.data) {
    return (
      <div role="status" aria-label={t("common.loading")} className="flex flex-col gap-6">
        <PanelSkeleton lines={3} />
        <PanelSkeleton lines={4} />
      </div>
    );
  }
  return (
    <>
      <SettingsForm kb={kb.data} />
      <RoleAccessPanel kb={kb.data} />
      <DeletePanel kb={kb.data} />
    </>
  );
}

function SettingsForm({ kb }: { kb: KnowledgeBaseResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateKnowledgeBase();
  const indicator = useSaveIndicator();
  const [activeSection, setActiveSection] = useState<Section>("general");
  const [pendingReindex, setPendingReindex] = useState<PendingReindex | null>(null);
  const [trackingSection, setTrackingSection] = useState<"chunking" | "embedding" | null>(null);
  const [resetKey, setResetKey] = useState(0);
  const formRef = useRef<HTMLFormElement>(null);
  const mode: ChunkMode = kb.chunking?.mode ?? "general";

  function readCurrent(patch?: Partial<KnowledgeBaseBody>): KnowledgeBaseBody | null {
    const formEl = formRef.current;
    if (!formEl) return null;
    if (!formEl.checkValidity()) {
      formEl.reportValidity();
      return null;
    }
    const base = kb.external
      ? readExternalSettings(new FormData(formEl), kb)
      : readKnowledgeSettings(new FormData(formEl), mode);
    return patch ? { ...base, ...patch } : base;
  }

  function saveNow(
    section: Section,
    body: KnowledgeBaseBody,
    reindexSection?: "chunking" | "embedding",
  ) {
    if ((body.embedding?.provider ?? null) !== null && !(body.embedding?.model ?? "").trim()) {
      return;
    }
    if (sameKnowledgeBody(body, kb)) return;
    setActiveSection(section);
    if (!reindexSection) indicator.markSaving();
    update.mutate(
      { path: { kb_id: kb.id }, body },
      {
        onSuccess: () => {
          if (reindexSection) {
            indicator.markIdle();
            setPendingReindex(null);
            setTrackingSection(reindexSection);
          } else {
            indicator.markSaved();
          }
        },
        onError: indicator.markIdle,
      },
    );
  }

  function commitReindexable(
    section: "chunking" | "embedding",
    patch?: Partial<KnowledgeBaseBody>,
  ) {
    const body = readCurrent(patch);
    if (!body) return;
    const changed =
      section === "embedding"
        ? !sameEmbedding(body.embedding, kb.embedding)
        : !sameChunking(body.chunking, kb.chunking);
    if (!changed) return;
    if (kb.document_count === 0) {
      saveNow(section, body);
      return;
    }
    const noneLabel = t("knowledge.noEmbedding");
    update.reset();
    setPendingReindex({
      section,
      body,
      summary:
        section === "embedding"
          ? t("knowledge.reindexConfirm.embeddingSummary", {
              from: formatEmbeddingChoice(kb.embedding, noneLabel),
              to: formatEmbeddingChoice(body.embedding, noneLabel),
            })
          : t("knowledge.reindexConfirm.chunkingSummary"),
    });
  }

  const stateFor = (section: Section): SaveIndicatorState =>
    activeSection === section ? indicator.status : "idle";

  return (
    <>
      <form
        key={resetKey}
        ref={formRef}
        onSubmit={(event: FormEvent<HTMLFormElement>) => event.preventDefault()}
        className="flex flex-col gap-6"
      >
        <Panel
          title={t("knowledge.general")}
          saveState={stateFor("general")}
          savingLabel={t("common.saving")}
          savedLabel={t("common.saved")}
        >
          <NameFields
            name={kb.name}
            description={kb.description}
            onBlurField={() => {
              const body = readCurrent();
              if (body) saveNow("general", body);
            }}
          />
        </Panel>
        {kb.external ? (
          <ExternalSourceFields
            kb={kb}
            saveState={stateFor("external")}
            savingLabel={t("common.saving")}
            savedLabel={t("common.saved")}
            onCommit={(apiIdOverride) => {
              const body = readCurrent();
              if (!body) return;
              if (apiIdOverride && body.external) body.external.api_id = apiIdOverride;
              saveNow("external", body);
            }}
          />
        ) : (
          <InternalSourcePanels
            kb={kb}
            mode={mode}
            stateFor={stateFor}
            trackingSection={trackingSection}
            onDismissTracking={() => setTrackingSection(null)}
            onChunkingBlur={() => commitReindexable("chunking")}
            onReaderChange={(next) => {
              const body = readCurrent(next);
              if (body) saveNow("chunking", body);
            }}
            onEmbeddingCommit={(embedding) => commitReindexable("embedding", { embedding })}
            onRetrievalCommit={(methodOverride) => {
              const body = readCurrent();
              if (!body) return;
              if (methodOverride && body.retrieval) body.retrieval.method = methodOverride;
              saveNow("retrieval", body);
            }}
          />
        )}
        {!pendingReindex ? (
          <FormError>{update.isError ? errorText(update.error) : null}</FormError>
        ) : null}
      </form>
      <ReindexConfirmModal
        kb={kb}
        pending={pendingReindex}
        saving={update.isPending}
        error={update.isError ? errorText(update.error) : null}
        onClose={() => setPendingReindex(null)}
        onConfirm={() => {
          if (pendingReindex) {
            saveNow(pendingReindex.section, pendingReindex.body, pendingReindex.section);
          }
        }}
        onCancel={() => {
          update.reset();
          setResetKey((current) => current + 1);
        }}
      />
    </>
  );
}

function ReindexConfirmModal({
  kb,
  pending,
  saving,
  error,
  onClose,
  onConfirm,
  onCancel,
}: {
  kb: KnowledgeBaseResponse;
  pending: PendingReindex | null;
  saving: boolean;
  error: string | null;
  onClose: () => void;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  return (
    <TypeToConfirmDialog
      open={pending !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={t("knowledge.reindexConfirm.title", { count: kb.document_count })}
      description={t("knowledge.reindexConfirm.description")}
      expectedText={kb.name}
      promptLabel={t("common.confirmType", { name: kb.name })}
      confirmLabel={t("knowledge.reindexConfirm.confirm")}
      cancelLabel={t("common.cancel")}
      variant="primary"
      pending={saving}
      error={error}
      onConfirm={onConfirm}
      onCancel={onCancel}
    >
      {pending ? (
        <p className="rounded-control border border-border bg-background px-3 py-2 font-mono text-xs">
          {pending.summary}
        </p>
      ) : null}
    </TypeToConfirmDialog>
  );
}

function InternalSourcePanels({
  kb,
  mode,
  stateFor,
  trackingSection,
  onDismissTracking,
  onChunkingBlur,
  onReaderChange,
  onEmbeddingCommit,
  onRetrievalCommit,
}: {
  kb: KnowledgeBaseResponse;
  mode: ChunkMode;
  stateFor: (section: Section) => SaveIndicatorState;
  trackingSection: "chunking" | "embedding" | null;
  onDismissTracking: () => void;
  onChunkingBlur: () => void;
  onReaderChange: (next: { reader: ReaderKind; reader_fallback: boolean }) => void;
  onEmbeddingCommit: (embedding: Required<EmbeddingBody>) => void;
  onRetrievalCommit: (methodOverride?: RetrievalMethod) => void;
}) {
  const { t } = useTranslation();
  const savingLabel = t("common.saving");
  const savedLabel = t("common.saved");
  return (
    <>
      <Panel
        title={t("knowledge.chunking")}
        description={t("knowledge.reindexHint")}
        saveState={stateFor("chunking")}
        savingLabel={savingLabel}
        savedLabel={savedLabel}
      >
        <ChunkingFields mode={mode} value={kb.chunking} onBlurGroup={onChunkingBlur} />
        <ReaderFields reader={kb.reader} fallback={kb.reader_fallback} onChange={onReaderChange} />
        {trackingSection === "chunking" ? (
          <InlineIndexingBanner kbId={kb.id} active onDismiss={onDismissTracking} />
        ) : null}
      </Panel>
      <Panel
        title={t("knowledge.embedding")}
        description={t("knowledge.reindexHint")}
        saveState={stateFor("embedding")}
        savingLabel={savingLabel}
        savedLabel={savedLabel}
      >
        <EmbeddingFields
          provider={kb.embedding?.provider}
          model={kb.embedding?.model}
          onCommit={onEmbeddingCommit}
        />
        {trackingSection !== "chunking" ? (
          <InlineIndexingBanner
            kbId={kb.id}
            active={trackingSection === "embedding"}
            onDismiss={onDismissTracking}
          />
        ) : null}
      </Panel>
      <Panel
        title={t("knowledge.retrieval")}
        description={t("knowledge.retrievalHint")}
        saveState={stateFor("retrieval")}
        savingLabel={savingLabel}
        savedLabel={savedLabel}
      >
        <RetrievalFields value={kb.retrieval} onCommit={onRetrievalCommit} />
      </Panel>
    </>
  );
}

function DeletePanel({ kb }: { kb: KnowledgeBaseResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const remove = useDeleteKnowledgeBase();
  const description = kb.document_count
    ? `${t("knowledge.deleteCountHint", { count: kb.document_count })} ${t("knowledge.deleteHint")}`
    : t("knowledge.deleteHint");

  return (
    <Panel title={t("knowledge.deleteTitle")} description={t("knowledge.deleteHint")}>
      <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
      <div>
        <TypeToConfirmButton
          label={t("common.delete")}
          title={t("knowledge.deleteConfirm", { name: kb.name })}
          description={description}
          expectedText={kb.name}
          promptLabel={t("common.confirmType", { name: kb.name })}
          confirmLabel={t("common.delete")}
          cancelLabel={t("common.cancel")}
          disabled={remove.isPending}
          onConfirm={() =>
            remove.mutate(
              { path: { kb_id: kb.id } },
              { onSuccess: () => router.push("/knowledge") },
            )
          }
        />
      </div>
    </Panel>
  );
}
