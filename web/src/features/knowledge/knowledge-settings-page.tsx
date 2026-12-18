"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import {
  type EmbeddingBody,
  type KnowledgeBaseBody,
  type KnowledgeBaseResponse,
  type ReaderKind,
  type RetrievalBody,
  useApiErrorText,
} from "@/shared/api";
import {
  Button,
  FormError,
  formText,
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
  formatChunkingSummary,
  formatEmbeddingChoice,
  readExternalSettings,
  sameChunking,
  sameEmbedding,
  sameIndexingSettings,
  sameKnowledgeBody,
} from "./knowledge-settings-compare";
import {
  type ChunkMode,
  ChunkingFields,
  NameFields,
  readKnowledgeSettings,
  RetrievalFields,
} from "./knowledge-settings-fields";
import { EmbeddingFields, ReaderFields } from "./source-fields";

type Section = "general" | "indexing" | "retrieval" | "external";

type PendingReindex = {
  body: KnowledgeBaseBody;
  summaries: string[];
};

/** A knowledge base's settings, live re-indexing status, and deleting it. */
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
    <div className="flex flex-col gap-6">
      <SettingsForm kb={kb.data} deletePanel={<DeletePanel kb={kb.data} />} />
    </div>
  );
}

function SettingsForm({ kb, deletePanel }: { kb: KnowledgeBaseResponse; deletePanel: ReactNode }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateKnowledgeBase();
  const indicator = useSaveIndicator();
  const [activeSection, setActiveSection] = useState<Section>("general");
  const [indexingDirty, setIndexingDirty] = useState(false);
  const [incompleteEmbedding, setIncompleteEmbedding] = useState(false);
  const [pendingReindex, setPendingReindex] = useState<PendingReindex | null>(null);
  const [trackingIndexing, setTrackingIndexing] = useState(false);
  const [resetKey, setResetKey] = useState(0);
  const formRef = useRef<HTMLFormElement>(null);
  const savedMode: ChunkMode = kb.chunking?.mode ?? "general";
  const [mode, setMode] = useState<ChunkMode>(savedMode);
  const [prevSavedMode, setPrevSavedMode] = useState<ChunkMode>(savedMode);

  if (prevSavedMode !== savedMode) {
    setPrevSavedMode(savedMode);
    setMode(savedMode);
  }

  function readForm(
    patch?: Partial<KnowledgeBaseBody>,
    report = false,
    modeOverride?: ChunkMode,
  ): KnowledgeBaseBody | null {
    const formEl = formRef.current;
    if (!formEl) return null;
    if (report && !formEl.checkValidity()) {
      formEl.reportValidity();
      return null;
    }
    const formData = new FormData(formEl);
    const domMode = formText(formData, "chunk_mode");
    const activeMode: ChunkMode =
      modeOverride ?? (domMode === "parent_child" || domMode === "general" ? domMode : mode);
    const base = kb.external
      ? readExternalSettings(formData, kb)
      : readKnowledgeSettings(formData, activeMode);
    return patch ? { ...base, ...patch } : base;
  }

  function refreshIndexingDirty(patch?: Partial<KnowledgeBaseBody>, modeOverride?: ChunkMode) {
    if (kb.external) return;
    const body = readForm(patch, false, modeOverride);
    if (!body) return;
    const hasProvider = (body.embedding?.provider ?? null) !== null;
    const hasModel = Boolean((body.embedding?.model ?? "").trim());
    setIncompleteEmbedding(hasProvider && !hasModel);
    setIndexingDirty(!sameIndexingSettings(body, kb));
  }

  function saveNow(section: Section, body: KnowledgeBaseBody, isReindex = false) {
    if ((body.embedding?.provider ?? null) !== null && !(body.embedding?.model ?? "").trim()) {
      setIncompleteEmbedding(true);
      return;
    }
    if (sameKnowledgeBody(body, kb)) return;
    setActiveSection(section);
    if (!isReindex) indicator.markSaving();
    update.mutate(
      { path: { kb_id: kb.id }, body },
      {
        onSuccess: () => {
          setIndexingDirty(false);
          setIncompleteEmbedding(false);
          if (isReindex) {
            indicator.markIdle();
            setPendingReindex(null);
            setTrackingIndexing(true);
          } else {
            indicator.markSaved();
          }
        },
        onError: indicator.markIdle,
      },
    );
  }

  /** Auto-save General/Retrieval without accidentally committing unsaved Indexing drafts. */
  function saveNonIndexing(
    section: "general" | "retrieval" | "external",
    patch?: Partial<KnowledgeBaseBody>,
  ) {
    const body = readForm(patch, true);
    if (!body) return;
    const safeBody: KnowledgeBaseBody = kb.external
      ? body
      : {
          ...body,
          chunking: kb.chunking,
          reader: kb.reader,
          reader_fallback: kb.reader_fallback,
          embedding: kb.embedding,
        };
    saveNow(section, safeBody);
  }

  function buildIndexingSummaries(body: KnowledgeBaseBody): string[] {
    const summaries: string[] = [];
    if (!sameChunking(body.chunking, kb.chunking)) {
      const chunkLabels = {
        general: t("knowledge.modeGeneral"),
        parentChild: t("knowledge.modeParentChild"),
        fullDoc: t("knowledge.parentFullDocument"),
      };
      summaries.push(
        t("knowledge.reindexConfirm.chunkingSummary", {
          from: formatChunkingSummary(kb.chunking, chunkLabels),
          to: formatChunkingSummary(body.chunking, chunkLabels),
        }),
      );
    }
    if (
      (body.reader ?? "builtin") !== (kb.reader ?? "builtin") ||
      (body.reader_fallback ?? false) !== kb.reader_fallback
    ) {
      summaries.push(
        t("knowledge.reindexConfirm.readerSummary", {
          from: t(`knowledge.readers.${kb.reader ?? "builtin"}`),
          to: t(`knowledge.readers.${body.reader ?? "builtin"}`),
        }),
      );
    }
    if (!sameEmbedding(body.embedding, kb.embedding)) {
      const noneLabel = t("knowledge.noEmbedding");
      summaries.push(
        t("knowledge.reindexConfirm.embeddingSummary", {
          from: formatEmbeddingChoice(kb.embedding, noneLabel),
          to: formatEmbeddingChoice(body.embedding, noneLabel),
        }),
      );
    }
    return summaries;
  }

  function commitIndexingDraft() {
    const body = readForm(undefined, true);
    if (!body) return;
    if ((body.embedding?.provider ?? null) !== null && !(body.embedding?.model ?? "").trim()) {
      setIncompleteEmbedding(true);
      return;
    }
    const summaries = buildIndexingSummaries(body);
    if (summaries.length === 0) {
      setIndexingDirty(false);
      return;
    }
    if (kb.document_count === 0) {
      saveNow("indexing", body);
      return;
    }
    update.reset();
    setPendingReindex({ body, summaries });
  }

  function discardIndexingDraft() {
    update.reset();
    setMode(savedMode);
    setIndexingDirty(false);
    setIncompleteEmbedding(false);
    setResetKey((current) => current + 1);
  }

  const stateFor = (section: Section): SaveIndicatorState =>
    activeSection === section ? indicator.status : "idle";

  const saveButtonLabel =
    kb.document_count > 0
      ? t("knowledge.indexingSection.saveAndReindex", { count: kb.document_count })
      : t("knowledge.indexingSection.save");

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
            onBlurField={() => saveNonIndexing("general")}
          />
        </Panel>
        {kb.external ? (
          <ExternalSourceFields
            kb={kb}
            saveState={stateFor("external")}
            savingLabel={t("common.saving")}
            savedLabel={t("common.saved")}
            onCommit={(apiIdOverride) => {
              const patch = apiIdOverride
                ? {
                    external: {
                      api_id: apiIdOverride,
                      knowledge_id: kb.external?.knowledge_id ?? "",
                    },
                  }
                : undefined;
              saveNonIndexing("external", patch);
            }}
          />
        ) : (
          <InternalSourcePanels
            kb={kb}
            mode={mode}
            stateFor={stateFor}
            indexingDirty={indexingDirty}
            trackingIndexing={trackingIndexing}
            onDismissTracking={() => setTrackingIndexing(false)}
            onModeChange={(nextMode) => {
              setMode(nextMode);
              requestAnimationFrame(() => refreshIndexingDirty(undefined, nextMode));
            }}
            onIndexingInput={() => requestAnimationFrame(() => refreshIndexingDirty())}
            onReaderChange={(next) => refreshIndexingDirty(next)}
            onEmbeddingChange={(embedding) => refreshIndexingDirty({ embedding })}
            onRetrievalCommit={(retrievalPatch) => {
              const body = readForm(undefined, true);
              if (!body) return;
              const retrieval = retrievalPatch
                ? { ...body.retrieval, ...retrievalPatch }
                : body.retrieval;
              saveNonIndexing("retrieval", { retrieval });
            }}
          />
        )}
        {!pendingReindex ? (
          <FormError>{update.isError ? errorText(update.error) : null}</FormError>
        ) : null}
      </form>
      {deletePanel}
      {indexingDirty ? (
        <StickyIndexingSaveBar
          incompleteEmbedding={incompleteEmbedding}
          saving={update.isPending}
          saveLabel={saveButtonLabel}
          onDiscard={discardIndexingDraft}
          onSave={commitIndexingDraft}
        />
      ) : null}
      <ReindexConfirmModal
        kb={kb}
        pending={pendingReindex}
        saving={update.isPending}
        error={update.isError ? errorText(update.error) : null}
        onClose={() => setPendingReindex(null)}
        onConfirm={() => {
          if (pendingReindex) saveNow("indexing", pendingReindex.body, true);
        }}
        onCancel={() => setPendingReindex(null)}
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
        <ul className="flex flex-col gap-1 rounded-control border border-border bg-background px-3 py-2 font-mono text-xs">
          {pending.summaries.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      ) : null}
    </TypeToConfirmDialog>
  );
}

function StickyIndexingSaveBar({
  incompleteEmbedding,
  saving,
  saveLabel,
  onDiscard,
  onSave,
}: {
  incompleteEmbedding: boolean;
  saving: boolean;
  saveLabel: string;
  onDiscard: () => void;
  onSave: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div
      role="region"
      aria-label={t("knowledge.indexingSection.unsaved")}
      className="sticky bottom-4 z-30 flex flex-wrap items-center justify-between gap-3 rounded-panel border border-border bg-surface/95 px-4 py-3 shadow-lg backdrop-blur-md"
    >
      <div className="flex items-center gap-2.5 text-sm">
        <span
          aria-hidden="true"
          className={
            incompleteEmbedding
              ? "size-2 shrink-0 rounded-full bg-warning"
              : "size-2 shrink-0 rounded-full bg-primary"
          }
        />
        <span className="font-medium text-foreground">
          {incompleteEmbedding
            ? t("knowledge.indexingSection.incompleteEmbedding")
            : t("knowledge.indexingSection.unsaved")}
        </span>
      </div>
      <div className="flex items-center gap-2">
        <Button variant="secondary" disabled={saving} onClick={onDiscard}>
          {t("knowledge.indexingSection.discard")}
        </Button>
        <Button disabled={saving || incompleteEmbedding} onClick={onSave}>
          {saveLabel}
        </Button>
      </div>
    </div>
  );
}

function InternalSourcePanels({
  kb,
  mode,
  stateFor,
  indexingDirty,
  trackingIndexing,
  onDismissTracking,
  onModeChange,
  onIndexingInput,
  onReaderChange,
  onEmbeddingChange,
  onRetrievalCommit,
}: {
  kb: KnowledgeBaseResponse;
  mode: ChunkMode;
  stateFor: (section: Section) => SaveIndicatorState;
  indexingDirty: boolean;
  trackingIndexing: boolean;
  onDismissTracking: () => void;
  onModeChange: (mode: ChunkMode) => void;
  onIndexingInput: () => void;
  onReaderChange: (next: { reader: ReaderKind; reader_fallback: boolean }) => void;
  onEmbeddingChange: (embedding: Required<EmbeddingBody>) => void;
  onRetrievalCommit: (patch?: Partial<RetrievalBody>) => void;
}) {
  const { t } = useTranslation();
  const savingLabel = t("common.saving");
  const savedLabel = t("common.saved");

  return (
    <>
      <Panel
        title={t("knowledge.indexingSection.title")}
        description={t("knowledge.indexingSection.hint")}
        saveState={stateFor("indexing")}
        savingLabel={savingLabel}
        savedLabel={savedLabel}
        actions={
          indexingDirty ? (
            <span className="inline-flex items-center gap-1.5 rounded-control border border-primary/30 bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
              <span aria-hidden="true" className="size-1.5 rounded-full bg-primary" />
              {t("knowledge.indexingSection.unsavedBadge")}
            </span>
          ) : null
        }
      >
        <div className="flex flex-col gap-5" onInput={onIndexingInput} onChange={onIndexingInput}>
          <ChunkingFields
            mode={mode}
            value={kb.chunking}
            onModeChange={onModeChange}
            onParentModeChange={onIndexingInput}
          />
          <ReaderFields
            reader={kb.reader}
            fallback={kb.reader_fallback}
            onChange={onReaderChange}
          />
          <div className="border-t border-border pt-4">
            <EmbeddingFields
              provider={kb.embedding?.provider}
              model={kb.embedding?.model}
              onChange={onEmbeddingChange}
            />
          </div>
        </div>
        <InlineIndexingBanner
          kbId={kb.id}
          active={trackingIndexing}
          onDismiss={onDismissTracking}
        />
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
