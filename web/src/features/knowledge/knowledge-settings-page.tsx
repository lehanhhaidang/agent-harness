"use client";

import { useRouter } from "next/navigation";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { type KnowledgeBaseBody, type KnowledgeBaseResponse, useApiErrorText } from "@/shared/api";
import {
  Button,
  ConfirmButton,
  Field,
  FieldControl,
  FormError,
  formText,
  PageHeader,
  Panel,
  SelectField,
  useToast,
} from "@/shared/ui";

import {
  useDeleteKnowledgeBase,
  useExternalApis,
  useKnowledgeBase,
  useUpdateKnowledgeBase,
} from "./knowledge-queries";
import {
  type ChunkMode,
  ChunkingFields,
  NameFields,
  readKnowledgeSettings,
  RetrievalFields,
} from "./knowledge-settings-fields";
import { RoleAccessPanel } from "./role-access-panel";
import { EmbeddingFields, ReaderFields } from "./source-fields";

/** A knowledge base's settings, who may read it, and deleting it. */
export function KnowledgeSettingsPage({ kbId }: { kbId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const kb = useKnowledgeBase(kbId);

  if (kb.isError) return <FormError>{errorText(kb.error)}</FormError>;
  if (!kb.data) return <p className="text-sm text-muted">{t("common.loading")}</p>;
  return (
    <>
      <PageHeader
        title={kb.data.name}
        description={t(`knowledge.searchModes.${kb.data.search_mode}`)}
      />
      <SettingsForm kb={kb.data} />
      <RoleAccessPanel kb={kb.data} />
      <DeletePanel kb={kb.data} />
    </>
  );
}

function readExternalSettings(form: FormData, kb: KnowledgeBaseResponse): KnowledgeBaseBody {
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

function SettingsForm({ kb }: { kb: KnowledgeBaseResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const update = useUpdateKnowledgeBase();
  const mode: ChunkMode = kb.chunking?.mode ?? "general";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = kb.external ? readExternalSettings(form, kb) : readKnowledgeSettings(form, mode);
    update.mutate(
      { path: { kb_id: kb.id }, body },
      { onSuccess: () => toast.add({ title: t("knowledge.saved") }) },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <Panel title={t("knowledge.general")}>
        <NameFields name={kb.name} description={kb.description} />
      </Panel>
      {kb.external ? (
        <ExternalSourceFields kb={kb} />
      ) : (
        <>
          <Panel title={t("knowledge.chunking")} description={t("knowledge.reindexHint")}>
            <ChunkingFields mode={mode} value={kb.chunking} />
            <ReaderFields reader={kb.reader} fallback={kb.reader_fallback} />
          </Panel>
          <Panel title={t("knowledge.embedding")} description={t("knowledge.reindexHint")}>
            <EmbeddingFields provider={kb.embedding?.provider} model={kb.embedding?.model} />
          </Panel>
          <Panel title={t("knowledge.retrieval")} description={t("knowledge.retrievalHint")}>
            <RetrievalFields value={kb.retrieval} />
          </Panel>
        </>
      )}
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
      <div className="flex justify-end">
        <Button type="submit" disabled={update.isPending}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}

function ExternalSourceFields({ kb }: { kb: KnowledgeBaseResponse }) {
  const { t } = useTranslation();
  const apis = useExternalApis();
  const current = kb.external?.api_id ?? "";
  const options = apis.data ?? [{ id: current, name: current }];
  return (
    <Panel title={t("knowledge.external.source")}>
      <SelectField
        name="api_id"
        label={t("knowledge.external.connection")}
        defaultValue={current}
        required
      >
        {options.map((api) => (
          <option key={api.id} value={api.id}>
            {api.name}
          </option>
        ))}
      </SelectField>
      <Field label={t("knowledge.external.knowledgeId")}>
        <FieldControl
          name="knowledge_id"
          required
          maxLength={512}
          defaultValue={kb.external?.knowledge_id}
        />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("knowledge.topK")}>
          <FieldControl
            name="top_k"
            type="number"
            required
            min={1}
            max={20}
            defaultValue={kb.retrieval?.top_k ?? 4}
          />
        </Field>
        <Field
          label={t("knowledge.scoreThreshold")}
          description={t("knowledge.scoreThresholdHint")}
        >
          <FieldControl
            name="score_threshold"
            type="number"
            min={0}
            max={1}
            step={0.05}
            defaultValue={kb.retrieval?.score_threshold ?? undefined}
          />
        </Field>
      </div>
    </Panel>
  );
}

function DeletePanel({ kb }: { kb: KnowledgeBaseResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const remove = useDeleteKnowledgeBase();
  return (
    <Panel title={t("knowledge.deleteTitle")} description={t("knowledge.deleteHint")}>
      <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
      <div>
        <ConfirmButton
          title={t("knowledge.deleteConfirm", { name: kb.name })}
          description={t("knowledge.deleteHint")}
          confirmLabel={t("common.delete")}
          cancelLabel={t("common.cancel")}
          onConfirm={() =>
            remove.mutate(
              { path: { kb_id: kb.id } },
              { onSuccess: () => router.push("/knowledge") },
            )
          }
        >
          {t("common.delete")}
        </ConfirmButton>
      </div>
    </Panel>
  );
}
