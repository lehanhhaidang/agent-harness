"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { CredentialField, readCredentialValues } from "@/features/providers";
import { type FormFieldResponse, type ToolSource, useApiErrorText } from "@/shared/api";
import { Badge, Button, DialogContent, DialogRoot, FormError } from "@/shared/ui";

import { schemaFields } from "./schema-fields";
import { readSchemaForm, SchemaForm } from "./schema-form";
import { useTryTool } from "./tool-queries";

export type TriableTool = {
  name: string;
  description: string;
  parameters: { [key: string]: unknown };
  source: ToolSource;
  settings_schema?: FormFieldResponse[];
  hints: { read_only: boolean; destructive: boolean };
};

/** These need a person's roles or a running chat, or start real work for one, which only the app's own chat has (spec P3-09, item 3). */
function needsChat(tool: TriableTool): boolean {
  return tool.source === "app" || tool.source === "workflow" || tool.name === "search_knowledge";
}

/** One real call with values the admin types. Nothing of it is stored except in the audit log. */
export function TryToolButton({ tool }: { tool: TriableTool }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  if (needsChat(tool)) {
    return (
      <Link href="/my-chats" className="text-xs font-medium text-primary hover:underline">
        {t("tools.try.inChat")}
      </Link>
    );
  }
  return (
    <>
      <Button variant="secondary" className="h-8 px-3" onClick={() => setOpen(true)}>
        {t("tools.try.button")}
      </Button>
      <DialogRoot open={open} onOpenChange={setOpen}>
        <DialogContent
          title={t("tools.try.title", { name: tool.name })}
          description={t("tools.try.description")}
          className="sm:max-w-2xl!"
        >
          <TryToolForm tool={tool} onClose={() => setOpen(false)} />
        </DialogContent>
      </DialogRoot>
    </>
  );
}

function TryToolForm({ tool, onClose }: { tool: TriableTool; onClose: () => void }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const attempt = useTryTool();
  const [invalid, setInvalid] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(!tool.hints.destructive);
  const fields = schemaFields(tool.parameters);
  const settings = tool.settings_schema ?? [];

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = readSchemaForm(form, fields);
    setInvalid(read.invalid);
    if (read.invalid.length) return;
    attempt.mutate({
      path: { tool: tool.name },
      body: { arguments: read.arguments, settings: readCredentialValues(form, settings) },
    });
  }

  if (!confirmed) {
    return (
      <div className="flex flex-col gap-4">
        <p className="text-sm">{t("tools.try.destructive")}</p>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button variant="danger" onClick={() => setConfirmed(true)}>
            {t("tools.try.continue")}
          </Button>
        </div>
      </div>
    );
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      {settings.length ? (
        <fieldset className="flex flex-col gap-4 rounded-control border border-border p-3">
          <legend className="px-1 text-xs text-muted">{t("tools.try.settings")}</legend>
          {settings.map((field) => (
            <CredentialField key={field.name} field={field} value={undefined} />
          ))}
        </fieldset>
      ) : null}
      <SchemaForm fields={fields} />
      <FormError>
        {invalid.length ? t("tools.try.invalid", { names: invalid.join(", ") }) : null}
      </FormError>
      <FormError>{attempt.isError ? errorText(attempt.error) : null}</FormError>
      {attempt.data ? (
        <section aria-label={t("tools.try.result")} className="flex flex-col gap-2" role="status">
          <div className="flex items-center gap-2 text-xs text-muted">
            <Badge tone={attempt.data.error_code ? "danger" : "success"}>
              {attempt.data.error_code ?? t("tools.try.ok")}
            </Badge>
            {t("tools.try.took", { ms: attempt.data.latency_ms })}
          </div>
          <pre className="max-h-72 overflow-y-auto rounded-control border border-border bg-background p-3 text-xs whitespace-pre-wrap">
            {attempt.data.text || t("toolArguments.empty")}
          </pre>
          {attempt.data.truncated ? (
            <p className="text-xs text-muted">{t("tools.try.truncated")}</p>
          ) : null}
        </section>
      ) : null}
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>
          {t("tools.try.close")}
        </Button>
        <Button type="submit" disabled={attempt.isPending}>
          {t(attempt.isPending ? "tools.try.running" : "tools.try.run")}
        </Button>
      </div>
    </form>
  );
}
