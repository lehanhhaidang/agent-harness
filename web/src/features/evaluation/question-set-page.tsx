"use client";

import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import {
  type QuestionResponse,
  type QuestionSourceResponse,
  type QuestionSetDetailResponse,
  useApiErrorText,
} from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import {
  Badge,
  Breadcrumbs,
  ConfirmButton,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  PageHeader,
  PanelSkeleton,
  useToast,
} from "@/shared/ui";

import {
  useAddQuestion,
  useDeleteQuestionSet,
  useQuestionSet,
  useRemoveQuestion,
  useRenameQuestionSet,
  useReplaceQuestion,
} from "./evaluation-queries";
import { GenerationStatus, SET_TONES } from "./generation-status";
import { QuestionFields, questionOf } from "./question-fields";
import { useQuestionSetSize } from "./question-set-size";

/** The questions of one set, written and changed by hand (spec P7-09). */
export function QuestionSetPage({ setId }: { setId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const set = useQuestionSet(setId);
  return (
    <>
      <Breadcrumbs
        ariaLabel={t("nav.breadcrumb")}
        backHref={ROUTES.questionSets}
        backLabel={t("evaluation.sets.title")}
        items={[
          { label: t("evaluation.title"), href: ROUTES.evaluations },
          { label: t("evaluation.sets.title"), href: ROUTES.questionSets },
          { label: set.data?.name ?? "" },
        ]}
      />
      <FormError>{set.isError ? errorText(set.error) : null}</FormError>
      {set.isPending ? <PanelSkeleton lines={4} /> : null}
      {set.data ? (
        <>
          <SetHeader set={set.data} />
          {set.data.generation ? (
            <GenerationStatus set={set.data} generation={set.data.generation} />
          ) : null}
          <Questions set={set.data} />
        </>
      ) : null}
    </>
  );
}

function SetHeader({ set }: { set: QuestionSetDetailResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const router = useRouter();
  const remove = useDeleteQuestionSet();
  const sizeOf = useQuestionSetSize();
  const generating = set.status === "generating";
  return (
    <PageHeader
      title={
        <span className="flex flex-wrap items-center gap-3">
          {set.name}
          {set.generation ? (
            <Badge tone={SET_TONES[set.status]}>{t(`evaluation.sets.status.${set.status}`)}</Badge>
          ) : null}
        </span>
      }
      description={sizeOf(set)}
      actions={
        <>
          <ConfirmButton
            variant="ghost"
            disabled={remove.isPending || generating}
            title={t("evaluation.sets.deleteTitle", { name: set.name })}
            description={t("evaluation.sets.deleteHint")}
            confirmLabel={t("common.delete")}
            cancelLabel={t("common.cancel")}
            onConfirm={() =>
              remove.mutate(
                { path: { set_id: set.id } },
                {
                  onSuccess: () => router.push(ROUTES.questionSets),
                  onError: (error) => toast.add({ title: errorText(error) }),
                },
              )
            }
          >
            {t("common.delete")}
          </ConfirmButton>
          <RenameDialog set={set} />
          {generating ? null : <AddQuestionDialog setId={set.id} />}
        </>
      }
    />
  );
}

function RenameDialog({ set }: { set: QuestionSetDetailResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const rename = useRenameQuestionSet();
  return (
    <FormDialog
      label={t("evaluation.sets.rename")}
      submitLabel={t("common.save")}
      variant="secondary"
      title={t("evaluation.sets.rename")}
      cancelLabel={t("common.cancel")}
      error={rename.isError ? errorText(rename.error) : null}
      pending={rename.isPending}
      onOpen={rename.reset}
      onSubmit={(form, close) =>
        rename.mutate(
          { path: { set_id: set.id }, body: { name: formText(form, "name") } },
          { onSuccess: close },
        )
      }
    >
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={200} defaultValue={set.name} />
      </Field>
    </FormDialog>
  );
}

function AddQuestionDialog({ setId }: { setId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const add = useAddQuestion();
  return (
    <FormDialog
      label={t("evaluation.sets.addQuestion")}
      title={t("evaluation.sets.addQuestion")}
      cancelLabel={t("common.cancel")}
      error={add.isError ? errorText(add.error) : null}
      pending={add.isPending}
      wide
      onOpen={add.reset}
      onSubmit={(form, close) =>
        add.mutate({ path: { set_id: setId }, body: questionOf(form) }, { onSuccess: close })
      }
    >
      <QuestionFields answerHint={t("evaluation.sets.expectedAnswerHint")} />
    </FormDialog>
  );
}

function Questions({ set }: { set: QuestionSetDetailResponse }) {
  const { t } = useTranslation();
  if (set.items.length === 0) {
    return (
      <p className="rounded-panel border border-border bg-surface px-4 py-8 text-center text-sm text-muted">
        {set.status === "generating"
          ? t("evaluation.generate.waiting")
          : t("evaluation.sets.noQuestions")}
      </p>
    );
  }
  return (
    <ol className="flex flex-col divide-y divide-border rounded-panel border border-border bg-surface text-sm">
      {set.items.map((item, index) => (
        <Question
          key={item.id}
          setId={set.id}
          item={item}
          number={index + 1}
          editable={set.status !== "generating"}
        />
      ))}
    </ol>
  );
}

function Question({
  setId,
  item,
  number,
  editable,
}: {
  setId: string;
  item: QuestionResponse;
  number: number;
  editable: boolean;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const replace = useReplaceQuestion();
  const remove = useRemoveQuestion();
  const path = { set_id: setId, question_id: item.id };
  return (
    <li className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-start sm:gap-4">
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="font-medium break-words whitespace-pre-wrap">
          {number}. {item.question}
        </span>
        <span className="break-words whitespace-pre-wrap text-muted">
          {item.expected_answer ?? t("evaluation.sets.noExpected")}
        </span>
        {item.criterion ? (
          <span className="break-words">
            <span className="text-muted">{t("evaluation.result.criterion")}:</span> {item.criterion}
          </span>
        ) : null}
        {item.source ? <Source source={item.source} /> : null}
      </div>
      {editable ? (
        <div className="flex shrink-0 gap-1">
          <FormDialog
            label={t("common.edit")}
            submitLabel={t("common.save")}
            variant="ghost"
            title={t("evaluation.sets.editQuestion")}
            cancelLabel={t("common.cancel")}
            error={replace.isError ? errorText(replace.error) : null}
            pending={replace.isPending}
            wide
            onOpen={replace.reset}
            onSubmit={(form, close) =>
              replace.mutate({ path, body: questionOf(form) }, { onSuccess: close })
            }
          >
            <QuestionFields
              question={item.question}
              expectedAnswer={item.expected_answer ?? ""}
              criterion={item.criterion ?? ""}
              answerHint={t("evaluation.sets.expectedAnswerHint")}
            />
          </FormDialog>
          <ConfirmButton
            variant="ghost"
            disabled={remove.isPending}
            title={t("evaluation.sets.removeQuestionTitle", { number })}
            description={t("evaluation.sets.deleteHint")}
            confirmLabel={t("common.remove")}
            cancelLabel={t("common.cancel")}
            onConfirm={() =>
              remove.mutate(
                { path },
                { onError: (error) => toast.add({ title: errorText(error) }) },
              )
            }
          >
            {t("common.remove")}
          </ConfirmButton>
        </div>
      ) : null}
    </li>
  );
}

/** Where a generated question comes from, to check it against. */
function Source({ source }: { source: QuestionSourceResponse }) {
  const { t } = useTranslation();
  return (
    <details className="text-xs text-muted">
      <summary className="cursor-pointer break-words">
        {t(`evaluation.generate.kind.${source.kind}.name`)} · {source.document_name}
      </summary>
      <p className="mt-2 border-l-2 border-border pl-3 break-words whitespace-pre-wrap">
        {source.passage}
      </p>
    </details>
  );
}
