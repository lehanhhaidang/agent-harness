"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { previewWorkflowFilterMutation, type FilterSettings, useApiErrorText } from "@/shared/api";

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
    <details className="rounded-control border border-border p-2">
      <summary className="cursor-pointer">{t("workflows.filter.preview")}</summary>
      <label className="mt-2 block text-xs text-muted">
        {t("workflows.filter.sample")}
        <textarea
          className="my-2 min-h-24 w-full rounded-control border border-border p-2 font-mono"
          value={sample}
          onChange={(e) => {
            preview.reset();
            setInvalid(false);
            setSample(e.target.value);
          }}
        />
      </label>
      <button
        type="button"
        disabled={!sample || preview.isPending}
        onClick={run}
        className="w-full rounded-control border border-border p-2"
      >
        {t("workflows.filter.preview")}
      </button>
      {invalid ? <p role="alert">{t("workflows.invalidBody")}</p> : null}
      {fresh && preview.error ? <p role="alert">{errorText(preview.error)}</p> : null}
      {fresh && preview.data ? (
        <pre className="max-h-64 overflow-auto text-xs">
          {JSON.stringify(preview.data, null, 2)}
        </pre>
      ) : null}
    </details>
  );
}
