"use client";

import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useConnections, useRecentChats } from "@/features/connections";
import { useApiErrorText } from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import { Button } from "@/shared/ui";

import { chatAddress } from "./chat-address";
import {
  ChoiceSetting,
  FlagSetting,
  Group,
  Hint,
  Nested,
  NumberSetting,
  RowList,
  TextSetting,
} from "./node-fields";
import type { SettingsProps } from "./node-settings";
import { buttonList, buttonRows } from "./send-buttons";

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
  const editing = props.settings.operation === "edit";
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
        label={t("workflows.send.operation")}
        value={editing ? "edit" : "send"}
        options={[
          { value: "send", label: t("workflows.send.operations.send") },
          { value: "edit", label: t("workflows.send.operations.edit") },
        ]}
        onChange={(value) => set("operation", value)}
        issue={props.issueOf("operation")}
      />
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
      {editing
        ? textSetting(
            "message_id",
            t("workflows.send.messageId"),
            false,
            t("workflows.send.messageIdHint", { example: "{{send.message_ids.0}}" }),
          )
        : null}
      <MessageFields {...props} editing={editing} channel={channel} />
      {editing ? null : (
        <FlagSetting
          label={t("workflows.send.silent")}
          value={props.settings.silent}
          onChange={(value) => set("silent", value)}
        />
      )}
    </>
  );
}

/** The Reply node: the same message, to the chat the run came from (spec W10-10). */
export function ChatReplySettings(props: SettingsProps) {
  const { t } = useTranslation();
  const waits = props.settings.wait === true;
  return (
    <>
      <Hint>{t("workflows.chat.replyHint")}</Hint>
      <MessageFields {...props} />
      <FlagSetting
        label={t("workflows.chat.wait")}
        hint={t("workflows.chat.waitHint", { example: `{{${props.node.key}.answer}}` })}
        value={waits}
        onChange={(on) =>
          props.onChange({ ...props.settings, wait: on || undefined, wait_minutes: undefined })
        }
      />
      {waits ? (
        <Nested>
          <NumberSetting
            label={t("workflows.chat.waitMinutes")}
            hint={t("workflows.chat.waitMinutesHint")}
            issue={props.issueOf("wait_minutes")}
            min={1}
            max={43_200}
            step={1}
            value={props.settings.wait_minutes ?? 60}
            onChange={(wait_minutes) => props.onChange({ ...props.settings, wait_minutes })}
          />
        </Nested>
      ) : null}
    </>
  );
}

/** What a message to a chat app says and how it looks. */
function MessageFields({
  editing = false,
  channel,
  ...props
}: SettingsProps & { editing?: boolean; channel?: string }) {
  const { t } = useTranslation();
  const set = (name: string, value: unknown) =>
    props.onChange({ ...props.settings, [name]: value });
  const hasFile = Boolean(String(props.settings.file ?? "").trim());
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
      {editing
        ? null
        : textSetting(
            "file",
            t("workflows.send.file"),
            false,
            t("workflows.send.fileHint", { example: "{{make_file.items}}" }),
          )}
      {!editing && hasFile ? (
        <>
          <ChoiceSetting
            label={t("workflows.send.fileAs")}
            value={String(props.settings.file_as ?? "document")}
            options={[
              { value: "document", label: t("workflows.send.fileAsOptions.document") },
              { value: "photo", label: t("workflows.send.fileAsOptions.photo") },
            ]}
            onChange={(value) => set("file_as", value)}
            hint={t("workflows.send.fileAsHint")}
            issue={props.issueOf("file_as")}
          />
          <FlagSetting
            label={t("workflows.send.caption")}
            value={props.settings.caption}
            onChange={(value) => set("caption", value)}
            hint={t("workflows.send.captionHint")}
          />
        </>
      ) : null}
      <Group
        label={t("workflows.send.buttons")}
        hint={t("workflows.send.buttonsHint")}
        issue={props.issueOf("buttons")}
      >
        <RowList
          items={buttonList(props.settings.buttons)}
          blank={{ text: "", url: "", sameRow: false }}
          addLabel={t("workflows.send.addButton")}
          onChange={(items) => set("buttons", buttonRows(items))}
          render={(item, change, index) => (
            <>
              <TextSetting
                inputKey={`${props.node.key}:${props.path ?? ""}:buttons:${index}:text`}
                label={t("workflows.send.buttonText")}
                value={item.text}
                variables={props.variables}
                onChange={(text) => change({ ...item, text })}
              />
              <ChoiceSetting
                label={t("workflows.send.buttonDoes")}
                value={"value" in item ? "value" : "url"}
                options={[
                  { value: "url", label: t("workflows.send.buttonKinds.url") },
                  { value: "value", label: t("workflows.send.buttonKinds.value") },
                ]}
                onChange={(kind) => {
                  const { text, sameRow } = item;
                  change(
                    kind === "value" ? { text, value: "", sameRow } : { text, url: "", sameRow },
                  );
                }}
              />
              {"value" in item ? (
                <TextSetting
                  inputKey={`${props.node.key}:${props.path ?? ""}:buttons:${index}:value`}
                  label={t("workflows.send.buttonValue")}
                  hint={t("workflows.send.buttonValueHint")}
                  value={item.value}
                  variables={props.variables}
                  onChange={(value) => change({ ...item, value })}
                />
              ) : (
                <TextSetting
                  inputKey={`${props.node.key}:${props.path ?? ""}:buttons:${index}:url`}
                  label={t("workflows.send.buttonUrl")}
                  value={item.url}
                  variables={props.variables}
                  onChange={(url) => change({ ...item, url })}
                />
              )}
              {index > 0 ? (
                <FlagSetting
                  label={t("workflows.send.sameRow")}
                  value={item.sameRow}
                  onChange={(sameRow) => change({ ...item, sameRow })}
                />
              ) : null}
            </>
          )}
        />
      </Group>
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
