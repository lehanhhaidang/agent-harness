"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type KnowledgeBaseBody, type PendingFileResponse, useApiErrorText } from "@/shared/api";
import { Breadcrumbs, cx, PageHeader } from "@/shared/ui";

import { useAddDocumentsFromFiles, useCreateKnowledgeBase } from "../knowledge-queries";
import { ProcessStep } from "./process-step";
import { SettingsStep } from "./settings-step";
import { UploadStep } from "./upload-step";

type Step = "upload" | "settings" | "process";
const STEPS: Step[] = ["upload", "settings", "process"];

/**
 * Create a knowledge base in three steps (sources: an established platform's dataset creation):
 * upload files, choose settings with a chunk preview, then follow indexing.
 */
export function KnowledgeWizard() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateKnowledgeBase();
  const addFiles = useAddDocumentsFromFiles();
  const [step, setStep] = useState<Step>("upload");
  const [files, setFiles] = useState<PendingFileResponse[]>([]);
  const [kbId, setKbId] = useState<string | null>(null);

  async function submit(settings: KnowledgeBaseBody) {
    // A retry after a failed add must not create a second base.
    const id = kbId ?? (await create.mutateAsync({ body: settings })).id;
    setKbId(id);
    if (files.length) {
      await addFiles.mutateAsync({
        path: { kb_id: id },
        body: { file_ids: files.map((f) => f.id) },
      });
    }
    setStep("process");
  }

  const failure = create.error ?? addFiles.error;
  return (
    <>
      <Breadcrumbs
        ariaLabel={t("nav.breadcrumb")}
        backHref="/knowledge"
        backLabel={t("knowledge.backToList")}
        items={[
          { label: t("nav.knowledge"), href: "/knowledge" },
          { label: t("knowledge.wizard.title") },
        ]}
      />
      <PageHeader
        title={t("knowledge.wizard.title")}
        description={t("knowledge.wizard.description")}
      />
      <ol className="flex gap-2 text-sm" aria-label={t("knowledge.wizard.steps")}>
        {STEPS.map((s, index) => (
          <li
            key={s}
            aria-current={s === step ? "step" : undefined}
            className={cx(
              "rounded-control px-3 py-1 transition-colors duration-150 motion-reduce:transition-none",
              s === step ? "bg-surface font-medium text-foreground shadow-xs" : "text-muted",
            )}
          >
            {index + 1}. {t(`knowledge.wizard.step.${s}`)}
          </li>
        ))}
      </ol>
      <div key={step} className="flex flex-col gap-6 animate-tab-in motion-reduce:animate-none">
        {step === "upload" ? (
          <UploadStep files={files} onFilesChange={setFiles} onNext={() => setStep("settings")} />
        ) : null}
        {step === "settings" ? (
          <SettingsStep
            files={files}
            pending={create.isPending || addFiles.isPending}
            error={failure ? errorText(failure) : null}
            onBack={() => setStep("upload")}
            onSubmit={(settings) => void submit(settings).catch(() => undefined)}
          />
        ) : null}
        {step === "process" && kbId ? <ProcessStep kbId={kbId} /> : null}
      </div>
    </>
  );
}
