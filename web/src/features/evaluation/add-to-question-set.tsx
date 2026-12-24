"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { Field, FieldControl, FormDialog, formText, SelectField, useToast } from "@/shared/ui";

import { useAddQuestion, useCreateQuestionSet, useQuestionSets } from "./evaluation-queries";
import { QuestionFields, questionOf } from "./question-fields";

const NEW_SET = "new";

/** Keeps a real question for evaluations, in a chosen set or a new one (spec P7-09). */
export function AddToQuestionSet({
  question,
  answer,
  followsUp,
}: {
  question: string;
  /** What the agent answered, to correct into the expected answer; empty when it failed. */
  answer: string;
  /** Other questions came before it in the conversation. */
  followsUp: boolean;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const [opened, setOpened] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);
  const sets = useQuestionSets(opened);
  const create = useCreateQuestionSet();
  const add = useAddQuestion();
  const open = sets.data?.filter((set) => set.status !== "generating");
  const target = chosen ?? open?.[0]?.id ?? NEW_SET;
  const error = sets.error ?? create.error ?? add.error;

  async function save(form: FormData, close: () => void) {
    let setId = target;
    if (setId === NEW_SET) {
      const created = await create.mutateAsync({ body: { name: formText(form, "name") } });
      // If the question is refused, the next try adds it to the set that now exists.
      setId = created.id;
      setChosen(setId);
    }
    await add.mutateAsync({ path: { set_id: setId }, body: questionOf(form) });
    close();
    toast.add({ title: t("evaluation.sets.added") });
  }

  return (
    <FormDialog
      label={t("evaluation.sets.addTo")}
      submitLabel={t("common.save")}
      variant="ghost"
      size="sm"
      title={t("evaluation.sets.addTo")}
      cancelLabel={t("common.cancel")}
      error={error ? errorText(error) : null}
      pending={!sets.data || create.isPending || add.isPending}
      wide
      onOpen={() => {
        setOpened(true);
        create.reset();
        add.reset();
      }}
      // A refusal shows in the dialog through the mutations.
      onSubmit={(form, close) => void save(form, close).catch(() => undefined)}
    >
      <SelectField
        label={t("evaluation.sets.set")}
        value={target}
        disabled={!sets.data}
        onValueChange={setChosen}
        options={[
          ...(open ?? []).map((set) => ({ value: set.id, label: set.name })),
          { value: NEW_SET, label: t("evaluation.sets.new") },
        ]}
      />
      {sets.data && target === NEW_SET ? (
        <Field label={t("evaluation.sets.newName")}>
          <FieldControl name="name" required maxLength={200} />
        </Field>
      ) : null}
      <QuestionFields
        question={question}
        expectedAnswer={answer}
        note={followsUp ? t("evaluation.sets.followsUp") : undefined}
        answerHint={
          answer ? t("evaluation.sets.agentAnswerHint") : t("evaluation.sets.expectedAnswerHint")
        }
      />
    </FormDialog>
  );
}
