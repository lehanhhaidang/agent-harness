"use client";

import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { type PromptStateResponse, useApiErrorText } from "@/shared/api";
import { Button, FormError, Panel, TextareaField, useToast } from "@/shared/ui";

import { PromptVariables } from "./prompt-variables";
import { usePublishPrompt, useSavePromptDraft } from "./role-queries";

const MAX_PROMPT_LENGTH = 50_000;

/**
 * The role's draft prompt. Saving keeps a draft only admins see; publishing
 * saves the draft and makes it the next numbered version end users get.
 */
export function PromptEditor({ appId, state }: { appId: string; state: PromptStateResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const [content, setContent] = useState(state.draft);
  const saveDraft = useSavePromptDraft(appId);
  const publish = usePublishPrompt(appId);
  const path = { role_id: state.role.id };
  const unsaved = content !== state.draft;
  const failure = saveDraft.error ?? publish.error;

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    saveDraft.mutate(
      { path, body: { content } },
      { onSuccess: () => toast.add({ title: t("prompt.draftSaved") }) },
    );
  }

  async function saveAndPublish() {
    publish.reset();
    if (unsaved) await saveDraft.mutateAsync({ path, body: { content } });
    const published = await publish.mutateAsync({ path });
    toast.add({
      title: t("prompt.publishedVersion", { version: published.published_version ?? 0 }),
    });
  }

  return (
    <Panel title={t("prompt.title")} description={t("prompt.description")}>
      <form onSubmit={save} className="flex flex-col gap-4">
        <TextareaField
          name="content"
          label={t("prompt.draft")}
          description={unsaved ? t("prompt.unsaved") : t("prompt.saved")}
          value={content}
          onChange={(event) => setContent(event.target.value)}
          maxLength={MAX_PROMPT_LENGTH}
          rows={14}
        />
        <PromptVariables />
        <FormError>{failure ? errorText(failure) : null}</FormError>
        <div className="flex justify-end gap-2">
          <Button type="submit" variant="secondary" disabled={!unsaved || saveDraft.isPending}>
            {t("prompt.saveDraft")}
          </Button>
          <Button
            disabled={content.trim() === "" || publish.isPending || saveDraft.isPending}
            onClick={() => void saveAndPublish().catch(() => undefined)}
          >
            {t("prompt.publish")}
          </Button>
        </div>
      </form>
    </Panel>
  );
}
