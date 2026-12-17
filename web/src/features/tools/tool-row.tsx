"use client";

import { useTranslation } from "react-i18next";

import { Badge } from "@/shared/ui";

import { schemaFields } from "./schema-fields";
import { type TriableTool, TryToolButton } from "./try-tool";

/** One tool with what the model reads about it: the full description and every argument. */
export function ToolRow({ tool, title }: { tool: TriableTool; title?: string }) {
  return (
    <li className="flex flex-col gap-2 border-t border-border py-3 first:border-t-0 first:pt-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{title ?? tool.name}</span>
        <code className="text-xs text-muted">{tool.name}</code>
        <ToolHints hints={tool.hints} />
        <span className="ml-auto">
          <TryToolButton tool={tool} />
        </span>
      </div>
      <p className="text-sm whitespace-pre-wrap text-muted">{tool.description}</p>
      <ToolArgumentsTable parameters={tool.parameters} />
    </li>
  );
}

export function ToolHints({ hints }: { hints: TriableTool["hints"] }) {
  const { t } = useTranslation();
  if (hints.destructive) return <Badge tone="warning">{t("tools.hints.destructive")}</Badge>;
  return hints.read_only ? <Badge>{t("tools.hints.readOnly")}</Badge> : null;
}

export function ToolArgumentsTable({
  parameters,
  defaultOpen,
}: {
  parameters: { [key: string]: unknown };
  defaultOpen?: boolean;
}) {
  const { t } = useTranslation();
  const fields = schemaFields(parameters);
  if (!fields.length) return null;
  return (
    <details open={defaultOpen} className="text-sm">
      <summary className="cursor-pointer text-xs font-medium text-primary">
        {t("tools.arguments", { count: fields.length })}
      </summary>
      <dl className="mt-2 flex flex-col gap-2 border-l border-border pl-3">
        {fields.map((field) => (
          <div key={field.path}>
            <dt>
              <code className="text-xs">{field.path}</code>{" "}
              <span className="text-xs text-muted">
                {field.options.length ? field.options.join(" | ") : field.kind}
                {field.required ? ` · ${t("tools.required")}` : ""}
              </span>
            </dt>
            {field.description ? (
              <dd className="text-xs whitespace-pre-wrap text-muted">{field.description}</dd>
            ) : null}
          </div>
        ))}
      </dl>
    </details>
  );
}
