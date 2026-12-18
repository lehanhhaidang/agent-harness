"use client";

import { useRef, type FocusEvent } from "react";
import { useTranslation } from "react-i18next";

import type {
  GeneralChunkingBody,
  KnowledgeBaseBody,
  ParentChildChunkingBody,
  ParentMode,
  ReaderKind,
  RetrievalBody,
  RetrievalMethod,
} from "@/shared/api";
import {
  Field,
  FieldControl,
  formChecked,
  formOptionalText,
  formText,
  SelectField,
  TextareaField,
} from "@/shared/ui";

export type ChunkMode = "general" | "parent_child";
type Chunking = KnowledgeBaseBody["chunking"];

/** Defaults shown in a new form; the backend ships the same suggested values. */
export const DEFAULT_GENERAL: GeneralChunkingBody = { max_chars: 500, overlap_chars: 50 };
export const DEFAULT_PARENT_CHILD: ParentChildChunkingBody = {
  parent_mode: "paragraph",
  parent_max_chars: 1024,
  child_max_chars: 512,
};

function formNumber(form: FormData, name: string): number {
  return Number(formText(form, name));
}

/** The chunking settings from a form that renders `ChunkingFields` for `mode`. */
export function readChunking(form: FormData, mode: ChunkMode): NonNullable<Chunking> {
  if (mode === "general") {
    return {
      mode,
      max_chars: formNumber(form, "max_chars"),
      overlap_chars: formNumber(form, "overlap_chars"),
    };
  }
  return {
    mode,
    parent_mode: formText(form, "parent_mode") as ParentMode,
    parent_max_chars: formNumber(form, "parent_max_chars"),
    child_max_chars: formNumber(form, "child_max_chars"),
  };
}

/** Name, chunking, reader, embedding, and retrieval from a form that renders all the fields below. */
export function readKnowledgeSettings(form: FormData, mode: ChunkMode): KnowledgeBaseBody {
  const threshold = formOptionalText(form, "score_threshold");
  return {
    name: formText(form, "name").trim(),
    description: formText(form, "description").trim(),
    chunking: readChunking(form, mode),
    reader: formText(form, "reader") as ReaderKind,
    reader_fallback: formChecked(form, "reader_fallback"),
    embedding: {
      provider: formOptionalText(form, "provider"),
      model: formOptionalText(form, "model"),
    },
    retrieval: {
      method: formText(form, "method") as RetrievalMethod,
      vector_weight: formNumber(form, "vector_weight"),
      top_k: formNumber(form, "top_k"),
      score_threshold: threshold === null ? null : Number(threshold),
    },
  };
}

export function NameFields({
  name = "",
  description = "",
  onBlurField,
}: {
  name?: string;
  description?: string;
  onBlurField?: () => void;
}) {
  const { t } = useTranslation();
  return (
    <>
      <Field label={t("fields.name")}>
        <FieldControl
          name="name"
          required
          maxLength={255}
          defaultValue={name}
          onBlur={onBlurField}
        />
      </Field>
      <TextareaField
        name="description"
        label={t("knowledge.descriptionField")}
        maxLength={2000}
        defaultValue={description}
        onBlur={onBlurField}
      />
    </>
  );
}

/** Chunk size settings for one mode. Pass `onModeChange` to allow switching modes. */
export function ChunkingFields({
  mode,
  value,
  onModeChange,
  onParentModeChange,
  onBlurGroup,
}: {
  mode: ChunkMode;
  value?: Chunking;
  onModeChange?: (mode: ChunkMode) => void;
  onParentModeChange?: () => void;
  onBlurGroup?: () => void;
}) {
  const { t } = useTranslation();
  const groupRef = useRef<HTMLDivElement>(null);
  const general = value?.mode === "general" ? value : DEFAULT_GENERAL;
  const parent = value?.mode === "parent_child" ? value : DEFAULT_PARENT_CHILD;

  function handleBlur(event: FocusEvent<HTMLDivElement>) {
    if (!onBlurGroup) return;
    const group = event.currentTarget;
    if (group.contains(event.relatedTarget as Node) || group.querySelector("[data-popup-open]")) {
      return;
    }
    onBlurGroup();
  }

  return (
    <div
      ref={groupRef}
      onBlur={handleBlur}
      onKeyDown={(event) => {
        if (event.key === "Enter" && onBlurGroup) {
          event.preventDefault();
          onBlurGroup();
        }
      }}
      className="flex flex-col gap-4"
    >
      <SelectField
        name="chunk_mode"
        label={t("knowledge.chunkMode")}
        description={onModeChange ? t("knowledge.chunkModeHint") : t("knowledge.chunkModeFixed")}
        value={mode}
        disabled={!onModeChange}
        onValueChange={(next) => onModeChange?.(next as ChunkMode)}
        options={[
          { value: "general", label: t("knowledge.modeGeneral") },
          { value: "parent_child", label: t("knowledge.modeParentChild") },
        ]}
      />
      {mode === "general" ? (
        <GeneralSizeFields value={general} />
      ) : (
        <ParentChildSizeFields
          value={parent}
          onParentModeChange={onParentModeChange}
          onCloseSelect={() => {
            requestAnimationFrame(() => {
              if (groupRef.current && !groupRef.current.contains(document.activeElement)) {
                onBlurGroup?.();
              }
            });
          }}
        />
      )}
    </div>
  );
}

function GeneralSizeFields({ value }: { value: GeneralChunkingBody }) {
  const { t } = useTranslation();
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <NumberField
        name="max_chars"
        label={t("knowledge.maxChars")}
        min={50}
        max={4000}
        value={value.max_chars}
      />
      <NumberField
        name="overlap_chars"
        label={t("knowledge.overlapChars")}
        min={0}
        max={2000}
        value={value.overlap_chars}
      />
    </div>
  );
}

function ParentChildSizeFields({
  value,
  onParentModeChange,
  onCloseSelect,
}: {
  value: ParentChildChunkingBody;
  onParentModeChange?: () => void;
  onCloseSelect?: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      <SelectField
        name="parent_mode"
        label={t("knowledge.parentMode")}
        defaultValue={value.parent_mode}
        onValueChange={() => onParentModeChange?.()}
        onOpenChange={(open) => {
          if (!open) onCloseSelect?.();
        }}
        options={[
          { value: "paragraph", label: t("knowledge.parentParagraph") },
          { value: "full_document", label: t("knowledge.parentFullDocument") },
        ]}
      />
      <NumberField
        name="parent_max_chars"
        label={t("knowledge.parentMaxChars")}
        min={50}
        max={4000}
        value={value.parent_max_chars}
      />
      <NumberField
        name="child_max_chars"
        label={t("knowledge.childMaxChars")}
        min={50}
        max={4000}
        value={value.child_max_chars}
      />
    </div>
  );
}

function NumberField({
  name,
  label,
  value,
  onBlur,
  ...limits
}: {
  name: string;
  label: string;
  value?: number | null;
  onBlur?: () => void;
  min?: number;
  max?: number;
  step?: number;
}) {
  return (
    <Field label={label}>
      <FieldControl
        name={name}
        type="number"
        required
        defaultValue={value ?? undefined}
        onBlur={onBlur}
        {...limits}
      />
    </Field>
  );
}

const METHODS: RetrievalMethod[] = ["hybrid", "vector", "full_text"];

/** Search method, weights, `top_k`, and threshold used when this base is searched on its own. */
export function RetrievalFields({
  value,
  onCommit,
}: {
  value?: RetrievalBody;
  onCommit?: (methodOverride?: RetrievalMethod) => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <SelectField
        name="method"
        label={t("knowledge.method")}
        defaultValue={value?.method ?? "hybrid"}
        onValueChange={(next) => requestAnimationFrame(() => onCommit?.(next as RetrievalMethod))}
        options={METHODS.map((method) => ({
          value: method,
          label: t(`knowledge.methods.${method}`),
        }))}
      />
      <NumberField
        name="vector_weight"
        label={t("knowledge.vectorWeight")}
        min={0}
        max={1}
        step={0.05}
        value={value?.vector_weight ?? 0.7}
        onBlur={() => onCommit?.()}
      />
      <NumberField
        name="top_k"
        label={t("knowledge.topK")}
        min={1}
        max={20}
        value={value?.top_k ?? 4}
        onBlur={() => onCommit?.()}
      />
      <Field label={t("knowledge.scoreThreshold")} description={t("knowledge.scoreThresholdHint")}>
        <FieldControl
          name="score_threshold"
          type="number"
          min={0}
          max={1}
          step={0.05}
          defaultValue={value?.score_threshold ?? undefined}
          onBlur={() => onCommit?.()}
        />
      </Field>
    </div>
  );
}
