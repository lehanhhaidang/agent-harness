"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type QuestionSetResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
import {
  Badge,
  ConfirmButton,
  Field,
  FieldControl,
  FileButton,
  FormDialog,
  FormError,
  ListCard,
  ListCardSkeleton,
  formText,
  useToast,
} from "@/shared/ui";

import {
  useCreateQuestionSet,
  useDeleteQuestionSet,
  useQuestionSets,
  useUploadQuestionSet,
} from "./evaluation-queries";
import { QUIET_LINK_BUTTON_CLASS } from "./evaluation-style";
import { GenerateQuestionsDialog } from "./generate-questions-dialog";
import { SET_TONES } from "./generation-status";
import { useQuestionFileErrorText } from "./question-file-error";

const TEMPLATE_HREF = "/console/api/evaluation/template";

export function QuestionSets() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const sets = useQuestionSets();
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-prose text-sm text-muted">{t("evaluation.sets.description")}</p>
        <div className="flex flex-wrap gap-2">
          <a href={TEMPLATE_HREF} download className={QUIET_LINK_BUTTON_CLASS}>
            {t("evaluation.sets.template")}
          </a>
          <GenerateQuestionsDialog />
          <NewQuestionSetDialog />
          <UploadQuestionSetDialog />
        </div>
      </div>
      <FormError>{sets.isError ? errorText(sets.error) : null}</FormError>
      {!sets.data && !sets.isError ? <ListCardSkeleton label={t("common.loading")} /> : null}
      {sets.data?.length === 0 ? (
        <p className="rounded-panel border border-border bg-surface px-4 py-8 text-center text-sm text-muted">
          {t("evaluation.sets.empty")}
        </p>
      ) : null}
      {sets.data?.length ? (
        <ListCard>
          {sets.data.map((set) => (
            <QuestionSetRow key={set.id} set={set} />
          ))}
        </ListCard>
      ) : null}
    </div>
  );
}

function QuestionSetRow({ set }: { set: QuestionSetResponse }) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const toast = useToast();
  const remove = useDeleteQuestionSet();
  return (
    <div className="relative flex items-center gap-4 px-4 py-2.5 text-sm hover:bg-foreground/4">
      <div className="flex min-w-0 flex-1 flex-col">
        <Link
          href={ROUTES.questionSet(set.id)}
          className="truncate font-medium after:absolute after:inset-0"
        >
          {set.name}
        </Link>
        <span className="text-xs text-muted">
          {t("evaluation.sets.size", { count: set.questions })} ·{" "}
          {t("evaluation.sets.withExpected", { count: set.with_expected_answer })}
        </span>
      </div>
      {set.status === "ready" ? null : (
        <Badge tone={SET_TONES[set.status]}>{t(`evaluation.sets.status.${set.status}`)}</Badge>
      )}
      <span className="hidden text-xs text-muted tabular-nums md:block">
        {format.dateTime(set.created_at)}
      </span>
      <div className="relative">
        <ConfirmButton
          variant="ghost"
          disabled={remove.isPending || set.status === "generating"}
          title={t("evaluation.sets.deleteTitle", { name: set.name })}
          description={t("evaluation.sets.deleteHint")}
          confirmLabel={t("common.delete")}
          cancelLabel={t("common.cancel")}
          onConfirm={() =>
            remove.mutate(
              { path: { set_id: set.id } },
              { onError: (error) => toast.add({ title: errorText(error) }) },
            )
          }
        >
          {t("common.delete")}
        </ConfirmButton>
      </div>
    </div>
  );
}

function NewQuestionSetDialog() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const create = useCreateQuestionSet();
  return (
    <FormDialog
      label={t("evaluation.sets.new")}
      variant="secondary"
      title={t("evaluation.sets.new")}
      description={t("evaluation.sets.newHint")}
      cancelLabel={t("common.cancel")}
      error={create.isError ? errorText(create.error) : null}
      pending={create.isPending}
      onOpen={create.reset}
      onSubmit={(form) =>
        create.mutate(
          { body: { name: formText(form, "name") } },
          { onSuccess: (created) => router.push(ROUTES.questionSet(created.id)) },
        )
      }
    >
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={200} />
      </Field>
    </FormDialog>
  );
}

function UploadQuestionSetDialog() {
  const { t } = useTranslation();
  const errorText = useQuestionFileErrorText();
  const toast = useToast();
  const upload = useUploadQuestionSet();
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");

  function choose(chosen: File) {
    setFile(chosen);
    if (!name.trim()) setName(chosen.name.replace(/\.[^.]+$/, ""));
  }

  return (
    <FormDialog
      label={t("evaluation.sets.upload")}
      title={t("evaluation.sets.upload")}
      description={t("evaluation.sets.uploadHint")}
      cancelLabel={t("common.cancel")}
      error={upload.isError ? errorText(upload.error) : null}
      pending={upload.isPending || !file}
      onOpen={() => {
        upload.reset();
        setFile(null);
        setName("");
      }}
      onSubmit={(form, close) => {
        if (!file) return;
        upload.mutate(
          { body: { file, name: formText(form, "name") } },
          {
            onSuccess: (created) => {
              close();
              if (created.ignored_columns.length > 0) {
                toast.add({
                  title: t("evaluation.sets.ignoredColumns", {
                    columns: created.ignored_columns.join(", "),
                  }),
                });
              }
            },
          },
        );
      }}
    >
      <FileButton accept=".xlsx,.csv" fileName={file?.name} onFile={choose}>
        {t("evaluation.sets.chooseFile")}
      </FileButton>
      <Field label={t("fields.name")}>
        <FieldControl
          name="name"
          required
          maxLength={200}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
      </Field>
    </FormDialog>
  );
}
