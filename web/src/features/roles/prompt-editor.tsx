"use client";

import { useState, type FocusEvent } from "react";
import { useTranslation } from "react-i18next";

import { type PromptStateResponse, useApiErrorText } from "@/shared/api";
import { Button, FormError, Panel, TextareaField, useSaveIndicator, useToast } from "@/shared/ui";

import { PromptVariables } from "./prompt-variables";
import { usePublishPrompt, useSavePromptDraft } from "./role-queries";

const MAX_PROMPT_LENGTH = 50_000;

/**
 * The role's draft prompt. Blurring the editor auto-saves the draft; publishing
 * explicitly saves and promotes it to the next numbered version end users receive.
 */
export function PromptEditor({ appId, state }: { appId: string; state: PromptStateResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const indicator = useSaveIndicator();
  const [content, setContent] = useState(state.draft);
  const saveDraft = useSavePromptDraft(appId);
  const publish = usePublishPrompt(appId);
  const path = { role_id: state.role.id };
  const unsaved = content !== state.draft;
  const failure = saveDraft.error ?? publish.error;

  function commitDraft(event: FocusEvent<HTMLTextAreaElement>) {
    // Clicking Publish blurs the textarea first; let `saveAndPublish` run both steps atomically.
    if ((event.relatedTarget as HTMLElement | null)?.hasAttribute("data-publish-trigger")) return;
    if (!unsaved || saveDraft.isPending || publish.isPending) return;
    indicator.markSaving();
    saveDraft.mutate(
      { path, body: { content } },
      { onSuccess: indicator.markSaved, onError: indicator.markIdle },
    );
  }

  async function saveAndPublish() {
    publish.reset();
    if (unsaved) {
      indicator.markSaving();
      await saveDraft.mutateAsync({ path, body: { content } });
      indicator.markSaved();
    }
    const published = await publish.mutateAsync({ path });
    toast.add({
      title: t("prompt.publishedVersion", { version: published.published_version ?? 0 }),
    });
  }

  return (
    <Panel
      title={t("prompt.title")}
      description={t("prompt.description")}
      saveState={indicator.status}
      savingLabel={t("prompt.savingDraft")}
      savedLabel={t("prompt.draftSaved")}
    >
      <div className="flex flex-col gap-4">
        <TextareaField
          name="content"
          label={t("prompt.draft")}
          description={unsaved && !indicator.isSaving ? t("prompt.unsaved") : undefined}
          value={content}
          onChange={(event) => setContent(event.target.value)}
          onBlur={commitDraft}
          maxLength={MAX_PROMPT_LENGTH}
          rows={14}
        />
        <PromptVariables />
        <FormError>{failure ? errorText(failure) : null}</FormError>
        <div className="flex justify-end">
          <Button
            data-publish-trigger=""
            disabled={content.trim() === "" || publish.isPending || saveDraft.isPending}
            onClick={() =>
              void saveAndPublish().catch(() => {
                indicator.markIdle();
              })
            }
          >
            {t("prompt.publish")}
          </Button>
        </div>
      </div>
    </Panel>
  );
}
