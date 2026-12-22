"use client";

import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useConnections, useRecentChats } from "@/features/connections";
import { useApiErrorText } from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import { Button } from "@/shared/ui";

import { chatAddress } from "./chat-address";
import { ChoiceSetting, FlagSetting, TextSetting } from "./node-fields";
import type { SettingsProps } from "./node-settings";

/** The Send message node: which connection, which chat, what to say, and how (spec P4-08, items 7-10). */
export function SendSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const connections = useConnections();
  const set = (name: string, value: unknown) =>
    props.onChange({ ...props.settings, [name]: value });
  const connectionId = String(props.settings.connection_id ?? "");
  const channel = connections.data?.find((c) => c.id === connectionId)?.channel;
  const chatHint =
    channel === "discord" ? t("workflows.send.discordChatHint") : t("workflows.send.chatHint");
  const options = (connections.data ?? []).map((c) => ({
    value: c.id,
    label: c.account.username ? `${c.name} (@${c.account.username})` : c.name,
  }));
  const textSetting = (name: string, label: string, multiline = false, hint?: string) => (
    <TextSetting
      inputKey={`${props.node.key}:${props.path ?? ""}:${name}`}
      label={label}
      value={props.settings[name]}
      variables={props.variables}
      onChange={(value) => set(name, value)}
      multiline={multiline}
      hint={hint}
      issue={props.issueOf(name)}
    />
  );

  return (
    <>
      <ChoiceSetting
        label={t("workflows.send.connection")}
        value={connectionId}
        options={options}
        onChange={(value) => set("connection_id", value)}
        issue={props.issueOf("connection_id")}
      />
      {connections.data?.length === 0 ? (
        <p className="text-xs text-muted">
          {t("workflows.send.noConnections")}{" "}
          <Link href={ROUTES.connections} className="text-primary hover:underline">
            {t("nav.connections")}
          </Link>
        </p>
      ) : null}
      {textSetting("chat", t("workflows.send.chat"), false, chatHint)}
      {connectionId ? (
        <RecentChats
          connectionId={connectionId}
          channel={channel}
          onPick={(chat) => set("chat", chat)}
        />
      ) : null}
      {textSetting("message", t("workflows.fields.message"), true)}
      <ChoiceSetting
        label={t("workflows.send.format")}
        value={String(props.settings.format ?? "markdown")}
        options={[
          { value: "markdown", label: t("workflows.send.formats.markdown") },
          { value: "plain", label: t("workflows.send.formats.plain") },
        ]}
        onChange={(value) => set("format", value)}
        issue={props.issueOf("format")}
      />
      {channel === "discord" ? (
        <FlagSetting
          label={t("workflows.send.mentionEveryone")}
          value={props.settings.mention_everyone}
          onChange={(value) => set("mention_everyone", value)}
          hint={t("workflows.send.mentionEveryoneHint")}
        />
      ) : null}
      {textSetting(
        "file",
        t("workflows.send.file"),
        false,
        t("workflows.send.fileHint", { example: "{{make_file.items}}" }),
      )}
    </>
  );
}

function RecentChats({
  connectionId,
  channel,
  onPick,
}: {
  connectionId: string;
  channel?: string;
  onPick: (chat: string) => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [asked, setAsked] = useState(false);
  const chats = useRecentChats(connectionId, asked);
  const notListed =
    channel === "discord" ? t("workflows.send.discordNotListed") : t("workflows.send.notListed");

  return (
    <div className="flex flex-col gap-1.5">
      <div>
        <Button
          variant="secondary"
          disabled={chats.isFetching}
          onClick={() => (asked ? void chats.refetch() : setAsked(true))}
        >
          {chats.isFetching ? t("common.loading") : t("workflows.send.recentChats")}
        </Button>
      </div>
      {chats.isError ? <p className="text-xs text-warning">{errorText(chats.error)}</p> : null}
      {chats.data?.length === 0 ? (
        <p className="text-xs text-muted">{t("workflows.send.noChats")}</p>
      ) : null}
      {chats.data?.length ? (
        <ul className="flex flex-col gap-1">
          {chats.data.map((chat) => (
            <li key={chat.id}>
              <Button
                variant="ghost"
                className="h-auto w-full justify-start px-2 py-1 text-left font-normal whitespace-normal text-foreground"
                onClick={() => onPick(chatAddress(channel, chat))}
              >
                <span>{chat.title}</span>
                <span className="text-xs text-muted">
                  {" "}
                  · {t(`workflows.send.chatKinds.${chat.kind}`)}
                  {chat.username ? ` · @${chat.username}` : ""}
                </span>
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      {asked && !chats.isFetching ? <p className="text-xs text-muted">{notListed}</p> : null}
    </div>
  );
}
