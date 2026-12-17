"use client";

import { Globe } from "lucide-react";
import { useTranslation } from "react-i18next";

import { type ToolImportResponse, useApiErrorText } from "@/shared/api";
import { Badge, CardGrid, CardGridSkeleton, FormError } from "@/shared/ui";

import { HttpToolDialog } from "./http-tool-dialog";
import { ImportDialog } from "./import-dialog";
import { ToolSourceCard } from "./tool-card";
import { useDeleteImport, useToolImports } from "./tool-queries";
import { ToolRow } from "./tool-row";
import { DeleteToolSource, UsedBy } from "./used-by";

/** Tools the workspace made from its own APIs: OpenAPI imports and single HTTP calls. */
export function ApisPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const imports = useToolImports();
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-2xl text-sm text-muted">{t("tools.apisDescription")}</p>
        <div className="flex gap-2">
          <HttpToolDialog />
          <ImportDialog />
        </div>
      </div>
      <FormError>{imports.isError ? errorText(imports.error) : null}</FormError>
      {!imports.data && !imports.isError ? (
        <CardGridSkeleton cards={3} label={t("common.loading")} />
      ) : null}
      {imports.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("tools.apisEmpty")}</p>
      ) : null}
      {imports.data?.length ? (
        <CardGrid>
          {imports.data.map((item) => (
            <ImportCard key={item.id} item={item} />
          ))}
        </CardGrid>
      ) : null}
    </>
  );
}

function ImportCard({ item }: { item: ToolImportResponse }) {
  const { t } = useTranslation();
  const remove = useDeleteImport();
  return (
    <ToolSourceCard
      icon={Globe}
      title={item.name}
      subtitle={item.server_url}
      toolCount={item.operations.length}
      badges={<Badge>{t(`tools.sources.${item.source}`)}</Badge>}
    >
      <div className="flex flex-wrap items-center gap-2">
        <UsedBy source={item.source} id={item.id} />
        <span className="ml-auto flex flex-wrap gap-2">
          {item.source === "http" ? (
            <HttpToolDialog importId={item.id} />
          ) : (
            <ImportDialog existing={item} />
          )}
          <DeleteToolSource
            source={item.source}
            id={item.id}
            name={item.name}
            remove={remove}
            onDelete={() => remove.mutate({ path: { import_id: item.id } })}
          />
        </span>
      </div>
      <ul className="flex flex-col">
        {item.operations.map((operation) => (
          <ToolRow
            key={operation.operation_id}
            title={`${operation.method} ${operation.path}`}
            tool={{
              ...operation,
              name: operation.tool_name ?? operation.operation_id,
              source: item.source,
            }}
          />
        ))}
      </ul>
    </ToolSourceCard>
  );
}
