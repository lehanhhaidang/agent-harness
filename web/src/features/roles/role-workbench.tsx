"use client";

import { type ReactNode } from "react";

import { RoleEditor } from "./role-editor";
import { RolePlayground } from "./role-playground";
import { useRoles } from "./role-queries";

/** A role's editor with the playground beside it on wide screens and below it on narrow ones. */
export function RoleWorkbench({
  appId,
  roleId,
  children,
}: {
  appId: string;
  roleId: string;
  children?: ReactNode;
}) {
  const roles = useRoles(appId);
  return (
    <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
      <div className="flex min-w-0 flex-col gap-6">
        <RoleEditor appId={appId} roleId={roleId} />
        {children}
      </div>
      {roles.data ? (
        <div className="xl:sticky xl:top-16 xl:border-l xl:border-border xl:pl-6">
          <RolePlayground roles={roles.data} roleId={roleId} />
        </div>
      ) : null}
    </div>
  );
}
