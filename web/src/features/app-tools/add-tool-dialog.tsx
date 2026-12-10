"use client";

import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type AppResponse,
  type AvailableToolResponse,
  type PolicyLimitsResponse,
  type RoleResponse,
  type ToolSource,
  useApiErrorText,
} from "@/shared/api";
import {
  Badge,
  Button,
  DialogContent,
  DialogRoot,
  FormError,
  Input,
  SkeletonLines,
  useToast,
} from "@/shared/ui";

import { useAttachTool, useAvailableTools } from "./app-tool-queries";
import { PolicyForm } from "./policy-form";

const SOURCES: readonly ToolSource[] = ["native", "mcp", "openapi", "http", "app"];

type DialogProps = { app: AppResponse; roles: RoleResponse[]; limits: PolicyLimitsResponse };

/** Pick a tool, then decide who may use it. Nothing is attached before that decision is saved. */
export function AddToolDialog(props: DialogProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button onClick={() => setOpen(true)}>{t("appTools.add")}</Button>
      <DialogRoot open={open} onOpenChange={setOpen}>
        <DialogContent title={t("appTools.add")} className="sm:max-w-2xl!">
          <AddToolSteps {...props} onClose={() => setOpen(false)} />
        </DialogContent>
      </DialogRoot>
    </>
  );
}

function AddToolSteps({ app, roles, limits, onClose }: DialogProps & { onClose: () => void }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const available = useAvailableTools(app.id);
  const attach = useAttachTool();
  const [picked, setPicked] = useState<AvailableToolResponse | null>(null);

  if (available.isError) return <FormError>{errorText(available.error)}</FormError>;
  if (!available.data) return <SkeletonLines rows={5} label={t("common.loading")} />;
  if (!picked) {
    return (
      <ToolPicker
        tools={available.data}
        onPick={(tool) => {
          attach.reset();
          setPicked(tool);
        }}
      />
    );
  }
  return (
    <div className="flex flex-col gap-4">
      <div>
        <code className="text-sm font-medium">{picked.tool}</code>
        <p className="line-clamp-3 text-sm text-muted">{picked.description}</p>
      </div>
      <PolicyForm
        tool={{
          ...picked,
          description: picked.description,
          modes: picked.suggested_modes,
          unavailable: null,
        }}
        roles={roles}
        anonymousRole={app.anonymous_role}
        limits={limits}
        submitLabel={t("appTools.attach")}
        pending={attach.isPending}
        error={attach.isError ? errorText(attach.error) : null}
        onCancel={() => setPicked(null)}
        onSubmit={(policy) =>
          attach.mutate(
            { path: { app_id: app.id }, body: { tool: picked.tool, ...policy } },
            {
              onSuccess: () => {
                toast.add({ title: t("appTools.attached", { name: picked.tool }) });
                onClose();
              },
            },
          )
        }
      />
    </div>
  );
}

function ToolPicker({
  tools,
  onPick,
}: {
  tools: AvailableToolResponse[];
  onPick: (tool: AvailableToolResponse) => void;
}) {
  const { t } = useTranslation();
  const [search, setSearch] = useState("");
  const wanted = search.trim().toLowerCase();
  const found = tools.filter((tool) =>
    `${tool.tool} ${tool.description}`.toLowerCase().includes(wanted),
  );
  return (
    <div className="flex flex-col gap-4">
      <Input
        type="search"
        autoFocus
        aria-label={t("appTools.search")}
        placeholder={t("appTools.search")}
        value={search}
        onChange={(event) => setSearch(event.target.value)}
      />
      {found.length === 0 ? <p className="text-sm text-muted">{t("appTools.noneFound")}</p> : null}
      {SOURCES.map((source) => {
        const group = found.filter((tool) => tool.source === source);
        return group.length ? (
          <section key={source} className="flex flex-col gap-2">
            <h3 className="text-xs font-medium text-muted">{t(`tools.sources.${source}`)}</h3>
            <ul className="flex flex-col gap-1">
              {group.map((tool) => (
                <PickerRow key={tool.tool} tool={tool} onPick={() => onPick(tool)} />
              ))}
            </ul>
          </section>
        ) : null;
      })}
      <p className="text-xs text-muted">
        {t("appTools.pickerHint")}{" "}
        <Link href="/tools" className="text-primary hover:underline">
          {t("appTools.openTools")}
        </Link>
      </p>
    </div>
  );
}

function PickerRow({ tool, onPick }: { tool: AvailableToolResponse; onPick: () => void }) {
  const { t } = useTranslation();
  const blocked = tool.attached || tool.unavailable !== null;
  return (
    <li className="flex items-center gap-3 rounded-control border border-border px-3 py-2">
      <div className="min-w-0 flex-1">
        <code className="text-sm">{tool.tool}</code>
        <p className="truncate text-xs text-muted">{tool.description}</p>
      </div>
      {tool.attached ? <Badge>{t("appTools.alreadyAttached")}</Badge> : null}
      {tool.unavailable ? (
        <Link href="/tools" className="text-xs text-warning hover:underline">
          {t(`appTools.unavailable.${tool.unavailable}`)}
        </Link>
      ) : null}
      {blocked ? null : (
        <Button variant="secondary" className="h-8 px-3" onClick={onPick}>
          {t("appTools.choose")}
        </Button>
      )}
    </li>
  );
}
