"use client";

import { useTranslation } from "react-i18next";

import {
  type GenerationResponse,
  type QuestionSetDetailResponse,
  type QuestionSetStatus,
  useApiErrorText,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { type BadgeTone, Button, FormError, Panel } from "@/shared/ui";

import { useAcceptQuestionSet, useStopGenerating } from "./evaluation-queries";

export const SET_TONES: Record<QuestionSetStatus, BadgeTone> = {
  ready: "success",
  generating: "warning",
  review: "neutral",
  failed: "danger",
};

/** How far generating a set is, and what the admin has to do before an evaluation can use it (spec P7-05a). */
export function GenerationStatus({
  set,
  generation,
}: {
  set: QuestionSetDetailResponse;
  generation: GenerationResponse;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const format = useFormat();
  const stop = useStopGenerating();
  const accept = useAcceptQuestionSet();
  const path = { set_id: set.id };
  const error = stop.error ?? accept.error;
  if (set.status === "ready") return null;
  return (
    <Panel>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div role="status" className="flex min-w-0 flex-1 basis-64 flex-col gap-1 text-sm">
          <span className="font-medium">
            {t(`evaluation.generate.now.${set.status}`, {
              made: format.number(generation.made),
              wanted: format.number(generation.wanted),
            })}
          </span>
          <span className="text-xs text-muted">
            {t("evaluation.generate.use", {
              calls: format.number(generation.requests),
              tokens: format.number(generation.input_tokens + generation.output_tokens),
              skipped: format.number(generation.skipped),
            })}
          </span>
        </div>
        {set.status === "generating" ? (
          <Button
            variant="secondary"
            disabled={stop.isPending}
            onClick={() => stop.mutate({ path })}
          >
            {t("evaluation.stop")}
          </Button>
        ) : null}
        {set.status === "review" ? (
          <Button
            disabled={accept.isPending || set.items.length === 0}
            onClick={() => accept.mutate({ path })}
          >
            {t("evaluation.generate.accept")}
          </Button>
        ) : null}
      </div>
      <FormError>{error ? errorText(error) : null}</FormError>
      <FormError>
        {generation.error_code ? <GenerationProblem code={generation.error_code} /> : null}
      </FormError>
    </Panel>
  );
}

function GenerationProblem({ code }: { code: string }) {
  const { t, i18n } = useTranslation();
  const key = `evaluation.generate.problems.${code}`;
  // The code comes from the server, so the key is only known at run time.
  return t(
    (i18n.exists(key)
      ? key
      : "evaluation.generate.problems.internal_error") as "evaluation.generate.problems.internal_error",
  );
}
