"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { FormDialog, formText, TextareaField } from "@/shared/ui";

import { type CurlRequest, parseCurl } from "./curl";

/** Fills the request from a pasted cURL command, and says what of it was left out. */
export function ImportCurl({ onImport }: { onImport: (request: CurlRequest) => void }) {
  const { t } = useTranslation();
  const [failed, setFailed] = useState(false);
  const [read, setRead] = useState<CurlRequest | null>(null);
  return (
    <div className="flex flex-col gap-1.5">
      <div>
        <FormDialog
          label={t("workflows.http.importCurl")}
          submitLabel={t("workflows.http.import")}
          variant="secondary"
          title={t("workflows.http.importCurl")}
          description={t("workflows.http.importCurlHint")}
          cancelLabel={t("common.cancel")}
          error={failed ? t("workflows.http.notCurl") : null}
          pending={false}
          wide
          onOpen={() => setFailed(false)}
          onSubmit={(form, close) => {
            const request = parseCurl(formText(form, "command"));
            setFailed(!request);
            if (!request) return;
            setRead(request);
            onImport(request);
            close();
          }}
        >
          <TextareaField
            name="command"
            label={t("workflows.http.command")}
            required
            rows={8}
            spellCheck={false}
            className="font-mono"
            placeholder="curl https://api.example.com/v1/orders -H 'Accept: application/json'"
          />
        </FormDialog>
      </div>
      {read?.secrets.length ? (
        <p role="status" className="text-xs text-warning">
          {t("workflows.http.secretsLeftOut", { names: read.secrets.join(", ") })}
        </p>
      ) : null}
      {read?.skipped.length ? (
        <p role="status" className="text-xs break-words text-warning">
          {t("workflows.http.skipped", { parts: read.skipped.join("  ·  ") })}
        </p>
      ) : null}
    </div>
  );
}
