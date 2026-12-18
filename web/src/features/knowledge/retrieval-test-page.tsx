"use client";

import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import {
  type RetrievalTestResponse,
  type RetrievedChunkResponse,
  useApiErrorText,
} from "@/shared/api";
import {
  Button,
  Field,
  FieldControl,
  FormError,
  formOptionalText,
  formText,
  Panel,
  PanelSkeleton,
  TextareaField,
} from "@/shared/ui";

import { useRetrievalTest } from "./knowledge-queries";

const DEFAULT_TEST_TOP_K = 4;

/** Ask the base a question as an end user would (source: an established platform's retrieval testing). */
export function RetrievalTestPage({ kbId }: { kbId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const test = useRetrievalTest();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const threshold = formOptionalText(form, "score_threshold");
    test.mutate({
      path: { kb_id: kbId },
      body: {
        query: formText(form, "query").trim(),
        top_k: Number(formText(form, "top_k")) || DEFAULT_TEST_TOP_K,
        score_threshold: threshold === null ? null : Number(threshold),
      },
    });
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Panel title={t("knowledge.test.title")} description={t("knowledge.test.hint")}>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <TextareaField name="query" label={t("knowledge.test.query")} required maxLength={2000} />
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("knowledge.topK")}>
              <FieldControl
                name="top_k"
                type="number"
                required
                min={1}
                max={20}
                defaultValue={DEFAULT_TEST_TOP_K}
              />
            </Field>
            <Field
              label={t("knowledge.scoreThreshold")}
              description={t("knowledge.scoreThresholdHint")}
            >
              <FieldControl name="score_threshold" type="number" min={0} max={1} step={0.05} />
            </Field>
          </div>
          <FormError>{test.isError ? errorText(test.error) : null}</FormError>
          <div className="flex justify-end">
            <Button type="submit" className="min-w-24" disabled={test.isPending}>
              {test.isPending ? t("common.loading") : t("knowledge.test.run")}
            </Button>
          </div>
        </form>
      </Panel>
      {test.isPending ? <PanelSkeleton lines={4} label={t("common.loading")} /> : null}
      {!test.isPending && test.data ? <TestResult result={test.data} /> : null}
    </div>
  );
}

function TestResult({ result }: { result: RetrievalTestResponse }) {
  const { t } = useTranslation();
  return (
    <Panel
      title={t("knowledge.test.results", { count: result.chunks.length })}
      description={
        result.method
          ? t(`knowledge.methods.${result.method}`)
          : t("knowledge.searchModes.external")
      }
    >
      {result.warnings.map((warning) => (
        <p key={warning} className="text-sm text-danger">
          {t(`knowledge.test.warnings.${warning}`)}
        </p>
      ))}
      {result.chunks.length === 0 ? (
        <p className="text-sm text-muted">{t("knowledge.test.nothing")}</p>
      ) : null}
      <ol className="flex flex-col gap-3">
        {result.chunks.map((chunk, index) => (
          <ResultChunk key={chunk.segment_id ?? `external-${index}`} chunk={chunk} />
        ))}
      </ol>
    </Panel>
  );
}

function score(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : value.toFixed(3);
}

function ResultChunk({ chunk }: { chunk: RetrievedChunkResponse }) {
  const { t } = useTranslation();
  return (
    <li className="flex flex-col gap-2 rounded-control border border-border p-3 text-sm">
      <p className="flex flex-wrap gap-x-3 text-xs text-muted tabular-nums">
        <span className="font-medium text-foreground">
          {t("knowledge.test.score", { score: score(chunk.score) })}
        </span>
        <span>{t("knowledge.test.vector", { score: score(chunk.vector_score) })}</span>
        <span>{t("knowledge.test.keyword", { score: score(chunk.keyword_score) })}</span>
        <span>
          {chunk.document_name || t("knowledge.test.untitled")}
          {chunk.page ? ` · ${t("knowledge.page", { page: chunk.page })}` : ""}
        </span>
      </p>
      <p className="whitespace-pre-wrap">{chunk.content}</p>
      {chunk.children.length ? (
        <details>
          <summary className="cursor-pointer text-xs text-muted">
            {t("knowledge.test.matchedChildren", { count: chunk.children.length })}
          </summary>
          <ul className="mt-2 flex flex-col gap-2">
            {chunk.children.map((child) => (
              <li key={child.segment_id} className="rounded-control bg-background p-2 text-xs">
                <span className="text-muted">
                  {t("knowledge.test.score", { score: score(child.score) })}
                </span>
                <p className="whitespace-pre-wrap">{child.content}</p>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </li>
  );
}
