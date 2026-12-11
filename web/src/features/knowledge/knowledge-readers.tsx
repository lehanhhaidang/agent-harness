"use client";

import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type RoleResponse, useApiErrorText } from "@/shared/api";
import { Button, CheckboxField, FormError } from "@/shared/ui";

import { useGrantKnowledgeBaseRoles } from "./knowledge-queries";

/**
 * Which roles of this app can read a linked knowledge base (spec P2-08 example 13). When none
 * can, the admin grants read access here; the grant only adds roles, so other apps keep theirs
 * (spec UI-01, knowledge).
 */
export function KnowledgeReaders({
  kbId,
  roleIds,
  appRoles,
}: {
  kbId: string;
  roleIds: readonly string[];
  appRoles: readonly RoleResponse[];
}) {
  const { t } = useTranslation();
  const readers = appRoles.filter((role) => roleIds.includes(role.id)).map((role) => role.name);
  if (readers.length) {
    return (
      <p className="pl-7 text-xs text-muted">
        {t("knowledge.app.readableBy", { roles: readers.join(", ") })}
      </p>
    );
  }
  return <GrantReaders kbId={kbId} appRoles={appRoles} />;
}

function GrantReaders({ kbId, appRoles }: { kbId: string; appRoles: readonly RoleResponse[] }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const grant = useGrantKnowledgeBaseRoles();
  const [chosen, setChosen] = useState<readonly string[]>(() =>
    appRoles.length === 1 ? appRoles.map((role) => role.id) : [],
  );
  return (
    <div className="ml-7 flex flex-col gap-2 rounded-control border border-warning/40 p-3">
      <p role="status" className="text-xs text-warning">
        {t("knowledge.app.noReader")}
      </p>
      <fieldset className="flex flex-wrap gap-x-4 gap-y-2">
        <legend className="sr-only">{t("knowledge.app.grantRoles")}</legend>
        {appRoles.map((role) => (
          <CheckboxField
            key={role.id}
            label={role.name}
            checked={chosen.includes(role.id)}
            onCheckedChange={(checked) =>
              setChosen(checked ? [...chosen, role.id] : chosen.filter((id) => id !== role.id))
            }
          />
        ))}
      </fieldset>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="button"
          disabled={chosen.length === 0 || grant.isPending}
          onClick={() => grant.mutate({ path: { kb_id: kbId }, body: { role_ids: [...chosen] } })}
        >
          {t("knowledge.app.grantRead")}
        </Button>
        <Link
          href={`/knowledge/${kbId}/settings`}
          className="text-xs font-medium text-primary hover:underline"
        >
          {t("knowledge.app.manageAccess")}
        </Link>
      </div>
      <FormError>{grant.isError ? errorText(grant.error) : null}</FormError>
    </div>
  );
}
