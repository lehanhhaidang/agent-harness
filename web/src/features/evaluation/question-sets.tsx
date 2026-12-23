"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type QuestionSetResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import {
  ConfirmButton,
  DialogContent,
  DialogRoot,
  Button,
  Field,
  FieldControl,
  FileButton,
  FormDialog,
  FormError,
  ListCard,
  ListCardSkeleton,
  SkeletonLines,
  formText,
  useToast,
} from "@/shared/ui";

import {
  useDeleteQuestionSet,
  useQuestionSet,
  useQuestionSets,
  useUploadQuestionSet,
} from "./evaluation-queries";
import { QUIET_LINK_BUTTON_CLASS } from "./evaluation-style";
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
  const [open, setOpen] = useState(false);
  return (
    <div className="flex items-center gap-4 px-4 py-2.5 text-sm">
      <div className="flex min-w-0 flex-1 flex-col">
        <span className="truncate font-medium">{set.name}</span>
        <span className="text-xs text-muted">
          {t("evaluation.sets.size", { count: set.questions })} ·{" "}
          {t("evaluation.sets.withExpected", { count: set.with_expected_answer })}
        </span>
      </div>
      <span className="hidden text-xs text-muted tabular-nums md:block">
        {format.dateTime(set.created_at)}
      </span>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
        {t("evaluation.sets.view")}
      </Button>
      <ConfirmButton
        variant="ghost"
        disabled={remove.isPending}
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
      <DialogRoot open={open} onOpenChange={setOpen}>
        <DialogContent title={set.name} size="xl">
          <Questions setId={set.id} />
        </DialogContent>
      </DialogRoot>
    </div>
  );
}

function Questions({ setId }: { setId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const set = useQuestionSet(setId);
  if (set.isError) return <FormError>{errorText(set.error)}</FormError>;
  if (!set.data) return <SkeletonLines rows={4} label={t("common.loading")} />;
  return (
    <ol className="flex flex-col divide-y divide-border text-sm">
      {set.data.items.map((item, index) => (
        <li key={index} className="flex flex-col gap-1 py-2.5">
          <span className="font-medium break-words whitespace-pre-wrap">
            {index + 1}. {item.question}
          </span>
          <span className="break-words whitespace-pre-wrap text-muted">
            {item.expected_answer ?? t("evaluation.sets.noExpected")}
          </span>
        </li>
      ))}
    </ol>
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
