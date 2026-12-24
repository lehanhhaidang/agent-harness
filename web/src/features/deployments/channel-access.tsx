"use client";

import { Plus, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useRecentChats } from "@/features/connections";
import {
  type AllowedChannelUserSchema,
  type ChannelDeploymentSettingsResponse,
  type ChatResponse,
  type DeploymentResponse,
  useApiErrorText,
} from "@/shared/api";
import { Button, FormError, Input, Panel, SelectField } from "@/shared/ui";

import { useUpdateDeployment } from "./deployment-queries";

function displayUserName(user: AllowedChannelUserSchema): string {
  if (user.name) return user.name;
  if (user.username) return `@${user.username}`;
  return user.id;
}

/** Who can chat with a channel bot: anyone, or an explicit allowlist of people (spec P4-08 item 18). */
export function ChannelAccessPanel({
  deployment,
  settings,
}: {
  deployment: DeploymentResponse;
  settings: ChannelDeploymentSettingsResponse;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
  const path = { deployment_id: deployment.id };

  return (
    <Panel
      layout="split"
      title={t("deployments.channel.whoCanChat")}
      description={t("deployments.channel.whoCanChatHint")}
    >
      <SelectField
        name="channel_access_mode"
        className="max-w-sm"
        label={t("deployments.channel.whoCanChat")}
        value={settings.access_mode}
        onValueChange={(next) =>
          update.mutate({
            path,
            body: { channel_access_mode: next === "allowlist" ? "allowlist" : "anyone" },
          })
        }
        options={[
          { value: "anyone", label: t("deployments.channel.accessModes.anyone") },
          { value: "allowlist", label: t("deployments.channel.accessModes.allowlist") },
        ]}
      />
      {settings.access_mode === "allowlist" ? (
        <AllowedUsersEditor
          connectionId={deployment.connection_id ?? ""}
          channel={deployment.channel ?? ""}
          users={settings.allowed_users}
          pending={update.isPending}
          onChange={(allowed_users) => update.mutate({ path, body: { allowed_users } })}
        />
      ) : null}
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </Panel>
  );
}

export function AllowedUsersEditor({
  connectionId,
  channel,
  users,
  pending,
  onChange,
}: {
  connectionId: string;
  channel: string;
  users: AllowedChannelUserSchema[];
  pending: boolean;
  onChange: (next: AllowedChannelUserSchema[]) => void;
}) {
  const { t } = useTranslation();
  const [pickerOpen, setPickerOpen] = useState(false);

  function addUser(entry: AllowedChannelUserSchema) {
    if (!users.some((u) => u.id === entry.id)) onChange([...users, entry]);
  }

  return (
    <div className="flex flex-col gap-3">
      <AllowedUserChips
        users={users}
        pending={pending}
        onRemove={(id) => onChange(users.filter((u) => u.id !== id))}
      />
      <div>
        <Button variant="secondary" type="button" onClick={() => setPickerOpen((prev) => !prev)}>
          <Plus size={14} aria-hidden="true" />
          {t("deployments.channel.addPeople")}
        </Button>
      </div>
      {pickerOpen ? (
        <AddPeoplePicker
          connectionId={connectionId}
          channel={channel}
          existingIds={new Set(users.map((u) => u.id))}
          pending={pending}
          onAdd={addUser}
        />
      ) : null}
    </div>
  );
}

function AllowedUserChips({
  users,
  pending,
  onRemove,
}: {
  users: AllowedChannelUserSchema[];
  pending: boolean;
  onRemove: (id: string) => void;
}) {
  const { t } = useTranslation();
  if (users.length === 0) {
    return <p className="text-xs text-muted">{t("deployments.channel.allowlistEmpty")}</p>;
  }
  return (
    <ul className="flex flex-wrap gap-2">
      {users.map((user) => {
        const label = displayUserName(user);
        return (
          <li
            key={user.id}
            className="inline-flex items-center gap-1.5 rounded-full border border-border bg-background/60 py-1 pr-1.5 pl-3 text-xs"
          >
            <span className="font-medium text-foreground">{label}</span>
            <span className="text-muted">({user.id})</span>
            <button
              type="button"
              disabled={pending}
              aria-label={t("deployments.channel.removePerson", { name: label })}
              onClick={() => onRemove(user.id)}
              className="rounded-full p-0.5 text-muted transition-colors hover:bg-foreground/10 hover:text-foreground disabled:opacity-40"
            >
              <X size={12} aria-hidden="true" />
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function AddPeoplePicker({
  connectionId,
  channel,
  existingIds,
  pending,
  onAdd,
}: {
  connectionId: string;
  channel: string;
  existingIds: Set<string>;
  pending: boolean;
  onAdd: (user: AllowedChannelUserSchema) => void;
}) {
  const { t } = useTranslation();
  const recent = useRecentChats(connectionId, true);
  const candidates = (recent.data ?? []).filter(
    (chat) => chat.kind === "private" && !existingIds.has(chat.id),
  );
  return (
    <div className="flex flex-col gap-3 rounded-control border border-border bg-background/40 p-3">
      <div className="flex flex-col gap-1.5">
        <p className="text-xs font-medium text-foreground">
          {t("deployments.channel.recentPeople")}
        </p>
        <RecentPeopleList
          loading={recent.isLoading}
          channel={channel}
          candidates={candidates}
          pending={pending}
          onAdd={onAdd}
        />
      </div>
      <ManualUserForm pending={pending} onAdd={onAdd} />
    </div>
  );
}

function RecentPeopleList({
  loading,
  channel,
  candidates,
  pending,
  onAdd,
}: {
  loading: boolean;
  channel: string;
  candidates: ChatResponse[];
  pending: boolean;
  onAdd: (user: AllowedChannelUserSchema) => void;
}) {
  const { t } = useTranslation();
  if (loading) return <p className="text-xs text-muted">{t("common.loading")}</p>;
  if (candidates.length === 0) {
    const emptyKey =
      channel === "discord"
        ? "deployments.channel.noRecentPeopleDiscord"
        : "deployments.channel.noRecentPeople";
    return <p className="text-xs text-muted">{t(emptyKey)}</p>;
  }
  return (
    <ul className="flex flex-wrap gap-1.5">
      {candidates.map((chat) => (
        <li key={chat.id}>
          <Button
            type="button"
            variant="secondary"
            disabled={pending}
            onClick={() => onAdd({ id: chat.id, name: chat.title, username: chat.username })}
          >
            <Plus size={12} aria-hidden="true" />
            {chat.title}
          </Button>
        </li>
      ))}
    </ul>
  );
}

function ManualUserForm({
  pending,
  onAdd,
}: {
  pending: boolean;
  onAdd: (user: AllowedChannelUserSchema) => void;
}) {
  const { t } = useTranslation();
  const [userId, setUserId] = useState("");
  const [name, setName] = useState("");

  function submit() {
    const cleanId = userId.trim();
    if (!cleanId) return;
    onAdd({ id: cleanId, name: name.trim() || cleanId });
    setUserId("");
    setName("");
  }

  return (
    <div className="flex flex-wrap items-end gap-2 border-t border-border pt-3">
      <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-muted">
        {t("deployments.channel.userId")}
        <Input
          value={userId}
          placeholder={t("deployments.channel.userIdPlaceholder")}
          onChange={(event) => setUserId(event.target.value)}
        />
      </label>
      <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-muted">
        {t("deployments.channel.userLabel")}
        <Input
          value={name}
          placeholder={t("deployments.channel.userLabelPlaceholder")}
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <Button
        type="button"
        variant="secondary"
        disabled={pending || !userId.trim()}
        onClick={submit}
      >
        {t("deployments.channel.addOne")}
      </Button>
    </div>
  );
}
