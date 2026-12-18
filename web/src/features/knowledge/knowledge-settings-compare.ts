import type { EmbeddingBody, KnowledgeBaseBody, KnowledgeBaseResponse } from "@/shared/api";
import { formText } from "@/shared/ui";

import { DEFAULT_GENERAL, DEFAULT_PARENT_CHILD } from "./knowledge-settings-fields";

export function sameChunking(
  next: KnowledgeBaseBody["chunking"],
  current: KnowledgeBaseResponse["chunking"],
): boolean {
  if (!next) return true;
  const currentMode = current?.mode ?? "general";
  if (next.mode !== currentMode) return false;
  if (next.mode === "general") {
    const ref = current?.mode === "general" ? current : DEFAULT_GENERAL;
    return next.max_chars === ref.max_chars && next.overlap_chars === ref.overlap_chars;
  }
  const ref = current?.mode === "parent_child" ? current : DEFAULT_PARENT_CHILD;
  return (
    next.parent_mode === ref.parent_mode &&
    next.parent_max_chars === ref.parent_max_chars &&
    next.child_max_chars === ref.child_max_chars
  );
}

export function sameEmbedding(
  next: EmbeddingBody | undefined,
  current: KnowledgeBaseResponse["embedding"],
): boolean {
  return (
    (next?.provider ?? null) === (current?.provider ?? null) &&
    (next?.model ?? null) === (current?.model ?? null)
  );
}

function sameRetrieval(
  next: KnowledgeBaseBody["retrieval"],
  current: KnowledgeBaseResponse["retrieval"],
): boolean {
  return (
    (next?.method ?? "hybrid") === (current?.method ?? "hybrid") &&
    (next?.vector_weight ?? 0.7) === (current?.vector_weight ?? 0.7) &&
    (next?.top_k ?? 4) === (current?.top_k ?? 4) &&
    (next?.score_threshold ?? null) === (current?.score_threshold ?? null)
  );
}

export function sameKnowledgeBody(body: KnowledgeBaseBody, kb: KnowledgeBaseResponse): boolean {
  if (body.name !== kb.name || (body.description ?? "") !== kb.description) return false;
  if (kb.external) {
    return (
      body.external?.api_id === kb.external.api_id &&
      body.external?.knowledge_id === kb.external.knowledge_id &&
      (body.retrieval?.top_k ?? 4) === (kb.retrieval?.top_k ?? 4) &&
      (body.retrieval?.score_threshold ?? null) === (kb.retrieval?.score_threshold ?? null)
    );
  }
  return (
    sameChunking(body.chunking, kb.chunking) &&
    sameEmbedding(body.embedding, kb.embedding) &&
    (body.reader ?? "builtin") === kb.reader &&
    (body.reader_fallback ?? false) === kb.reader_fallback &&
    sameRetrieval(body.retrieval, kb.retrieval)
  );
}

export function sameIndexingSettings(
  next: KnowledgeBaseBody,
  current: KnowledgeBaseResponse,
): boolean {
  return (
    sameChunking(next.chunking, current.chunking) &&
    sameEmbedding(next.embedding, current.embedding) &&
    (next.reader ?? "builtin") === current.reader &&
    (next.reader_fallback ?? false) === current.reader_fallback
  );
}

export function formatEmbeddingChoice(
  embedding: EmbeddingBody | KnowledgeBaseResponse["embedding"],
  noneLabel: string,
): string {
  return embedding?.provider && embedding?.model
    ? `${embedding.provider} / ${embedding.model}`
    : noneLabel;
}

export function formatChunkingSummary(
  chunking: KnowledgeBaseBody["chunking"] | KnowledgeBaseResponse["chunking"],
  labels: { general: string; parentChild: string; fullDoc: string },
): string {
  if (!chunking || chunking.mode === "general") {
    const g = chunking?.mode === "general" ? chunking : DEFAULT_GENERAL;
    return `${labels.general} (${g.max_chars ?? DEFAULT_GENERAL.max_chars} / ${g.overlap_chars ?? DEFAULT_GENERAL.overlap_chars})`;
  }
  const parent =
    chunking.parent_mode === "full_document"
      ? labels.fullDoc
      : String(chunking.parent_max_chars ?? DEFAULT_PARENT_CHILD.parent_max_chars);
  return `${labels.parentChild} (${parent} / ${chunking.child_max_chars ?? DEFAULT_PARENT_CHILD.child_max_chars})`;
}

export function readExternalSettings(form: FormData, kb: KnowledgeBaseResponse): KnowledgeBaseBody {
  const threshold = formText(form, "score_threshold").trim();
  return {
    name: formText(form, "name").trim(),
    description: formText(form, "description").trim(),
    external: {
      api_id: formText(form, "api_id"),
      knowledge_id: formText(form, "knowledge_id").trim(),
    },
    retrieval: {
      ...kb.retrieval,
      top_k: Number(formText(form, "top_k")),
      score_threshold: threshold ? Number(threshold) : null,
    },
  };
}
