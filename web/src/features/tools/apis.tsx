"use client";

import { useTranslation } from "react-i18next";

import { type ToolImportResponse, useApiErrorText } from "@/shared/api";
import { Badge, FormError, ListCardSkeleton, Panel } from "@/shared/ui";

import { HttpToolDialog } from "./http-tool-dialog";
import { ImportDialog } from "./import-dialog";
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
        <ListCardSkeleton rows={3} dot={false} label={t("common.loading")} />
      ) : null}
      {imports.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("tools.apisEmpty")}</p>
      ) : null}
      {imports.data?.map((item) => (
        <ImportPanel key={item.id} item={item} />
      ))}
    </>
  );
}

function ImportPanel({ item }: { item: ToolImportResponse }) {
  const { t } = useTranslation();
  const remove = useDeleteImport();
  return (
    <Panel
      title={item.name}
      description={item.server_url}
      actions={
        <>
          <UsedBy source={item.source} id={item.id} />
          <Badge>{t(`tools.sources.${item.source}`)}</Badge>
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
        </>
      }
    >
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
    </Panel>
  );
}
