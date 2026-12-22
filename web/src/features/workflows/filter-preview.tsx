"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { previewWorkflowFilterMutation, type FilterSettings, useApiErrorText } from "@/shared/api";
import { Button, Disclosure, FormError, TextareaField } from "@/shared/ui";

function sampleObject(sample: string) {
  const data = JSON.parse(sample);
  if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error();
  return data;
}

export function FilterPreview({ settings, linked }: { settings: FilterSettings; linked: boolean }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [sample, setSample] = useState("");
  const preview = useMutation(previewWorkflowFilterMutation());
  const [invalid, setInvalid] = useState(false);
  const request = preview.variables?.body;
  const fresh = request?.settings === settings && request.linked === linked;
  function run() {
    try {
      const data = sampleObject(sample);
      setInvalid(false);
      preview.mutate({ body: { sample: data, settings, linked } });
    } catch {
      setInvalid(true);
    }
  }
  return (
    <Disclosure variant="inline" title={t("workflows.filter.preview")}>
      <TextareaField
        label={t("workflows.extras.example")}
        description={t("workflows.filter.sample")}
        error={invalid ? t("workflows.invalidBody") : null}
        value={sample}
        onChange={(event) => {
          preview.reset();
          setInvalid(false);
          setSample(event.target.value);
        }}
      />
      <Button variant="secondary" disabled={!sample || preview.isPending} onClick={run}>
        {t("workflows.filter.preview")}
      </Button>
      {fresh && preview.error ? <FormError>{errorText(preview.error)}</FormError> : null}
      {fresh && preview.data ? (
        <pre className="max-h-64 overflow-x-scroll overflow-y-auto rounded-control bg-foreground/5 p-3 text-xs">
          {JSON.stringify(preview.data, null, 2)}
        </pre>
      ) : null}
    </Disclosure>
  );
}
