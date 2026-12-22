"use client";

import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import type { Path } from "@/shared/api";
import { Input } from "@/shared/ui";

import type { FieldIssue } from "./field-issues";
import { handlesOf } from "./graph";
import { ChoiceSetting, Row } from "./node-fields";
import type { SettingsProps } from "./node-settings";
import {
  BINDING_MIME,
  displayPath,
  type Dropped,
  droppedPath,
  parsePath,
  relativePath,
} from "./paths";
import { record } from "./transform-config";

type PathSettingProps = {
  label: string;
  hint?: string;
  issue?: FieldIssue;
  path: unknown;
  onChange: (path: Path) => void;
  options?: string[];
  placeholder?: string;
  /** The type a dropped field must have; any other type is refused with a message. */
  kind?: string;
  /** Takes the whole dropped field, for a setting that also keeps the node and port. */
  onDropField?: (field: Dropped) => void;
};

/** A path into the data, typed with dots or dropped from the Input panel. */
export function PathSetting(props: PathSettingProps) {
  const { label, hint, issue, path, onChange, options, placeholder, kind, onDropField } = props;
  const { t } = useTranslation();
  const id = useId();
  const [refused, setRefused] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const shown =
    refused && issue
      ? { ...issue, message: t("workflows.editor.mismatch") }
      : refused
        ? { setting: "", message: t("workflows.editor.mismatch") }
        : issue;
  return (
    <Row label={label} hint={hint} issue={shown}>
      <Input
        className="font-mono"
        list={options ? id : undefined}
        placeholder={placeholder}
        value={editing ?? displayPath(path)}
        aria-invalid={refused || Boolean(issue?.message)}
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          const field = droppedPath(event.dataTransfer.getData(BINDING_MIME));
          if (!field) return;
          const mismatch = Boolean(kind && kind !== "presence" && kind !== field.kind);
          setRefused(mismatch);
          if (mismatch) return;
          setEditing(null);
          if (onDropField) onDropField(field);
          else onChange(relativePath(field));
        }}
        onBlur={() => setEditing(null)}
        onChange={(event) => {
          setRefused(false);
          setEditing(event.target.value);
          onChange(parsePath(event.target.value));
        }}
      />
      {options ? (
        <datalist id={id}>
          {options.map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>
      ) : null}
    </Row>
  );
}

/** The list a node reads: which step, which of its outputs, and where the list sits in it. */
export function SourceSetting({
  settings,
  variables,
  upstream,
  onChange,
  issueOf,
  optional = false,
}: Pick<SettingsProps, "settings" | "variables" | "upstream" | "onChange" | "issueOf"> & {
  /** The node also works without a list; clearing the field removes the binding. */
  optional?: boolean;
}) {
  const { t } = useTranslation();
  const source = record(settings.source);
  const owner = upstream?.find((node) => node.key === source.node_key);
  const ports = Array.from(new Set(owner ? handlesOf(owner) : [])).filter((p) => p !== "error");
  const save = (next: unknown) => onChange({ ...settings, source: next });
  return (
    <>
      <PathSetting
        label={t(optional ? "workflows.forms.sourceOptional" : "workflows.forms.source")}
        hint={t("workflows.forms.sourceHint")}
        placeholder="fetch.items"
        issue={issueOf("source")}
        options={variables}
        path={source.node_key ? [source.node_key, ...((source.path as Path) ?? [])] : []}
        onDropField={({ node_key, port, path }) => save({ node_key, port, path })}
        onChange={([key, ...path]) => {
          if (key === undefined && optional) {
            save(undefined);
            return;
          }
          const node = upstream?.find((item) => item.key === key);
          const handles = node ? handlesOf(node) : [];
          save({
            node_key: String(key ?? ""),
            path,
            port:
              key === source.node_key
                ? source.port
                : handles.includes("out")
                  ? "out"
                  : (handles[0] ?? "out"),
          });
        }}
      />
      {ports.length > 1 ? (
        <ChoiceSetting
          label={t("workflows.extras.port")}
          value={source.port}
          options={ports.map((port) => ({
            value: port,
            label: t("workflows.handles." + port, { defaultValue: port }),
          }))}
          onChange={(port) => save({ ...source, port })}
        />
      ) : null}
    </>
  );
}
