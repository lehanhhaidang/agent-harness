"use client";

import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { checkResultText } from "@/features/providers";
import { type DefaultEmbeddingResponse, useApiErrorText } from "@/shared/api";
import { Button, FormError, formOptionalText, Panel, useToast } from "@/shared/ui";

import { useDefaultEmbedding, useSetDefaultEmbedding } from "./knowledge-queries";
import { EmbeddingFields } from "./source-fields";

/** The embedding model new knowledge bases start with, tested once when it is saved. */
export function DefaultEmbeddingPanel() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const current = useDefaultEmbedding();
  return (
    <Panel
      title={t("knowledge.defaultEmbedding.title")}
      description={t("knowledge.defaultEmbedding.description")}
    >
      <FormError>{current.isError ? errorText(current.error) : null}</FormError>
      {current.data ? <DefaultEmbeddingForm current={current.data} /> : null}
    </Panel>
  );
}

function DefaultEmbeddingForm({ current }: { current: DefaultEmbeddingResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const save = useSetDefaultEmbedding();
  const [incomplete, setIncomplete] = useState(false);
  const chosen = current.automatic ? null : current.embedding;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const provider = formOptionalText(form, "provider");
    const model = formOptionalText(form, "model");
    setIncomplete(Boolean(provider && !model));
    if (provider && !model) return;
    save.mutate(
      { body: { embedding: provider && model ? { provider, model } : null } },
      {
        onSuccess: (result) => {
          if (result.ok) toast.add({ title: t("knowledge.defaultEmbedding.saved") });
        },
      },
    );
  }

  function failure() {
    if (incomplete) return t("knowledge.indexingSection.incompleteEmbedding");
    if (save.isError) return errorText(save.error);
    if (!save.data || save.data.ok) return null;
    return `${t("knowledge.defaultEmbedding.notSaved")} ${t(checkResultText(save.data))}`;
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <EmbeddingFields
        provider={chosen?.provider}
        model={chosen?.model}
        emptyLabel={t("knowledge.defaultEmbedding.automatic")}
      />
      {current.automatic ? (
        <p className="text-sm text-muted">
          {current.embedding
            ? t("knowledge.defaultEmbedding.automaticNow", { model: current.embedding.model })
            : t("knowledge.defaultEmbedding.automaticNone")}
        </p>
      ) : null}
      <FormError>{failure()}</FormError>
      <div className="flex justify-end">
        <Button type="submit" disabled={save.isPending}>
          {save.isPending
            ? t("knowledge.defaultEmbedding.testing")
            : t("knowledge.defaultEmbedding.save")}
        </Button>
      </div>
    </form>
  );
}
