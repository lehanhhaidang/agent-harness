"use client";
import type { SettingsProps } from "./node-settings";
import { useTranslation } from "react-i18next";
import { ModelChoiceFields } from "@/features/providers";
import {
  byMark,
  initialMetric,
  initialSort,
  initialAssignment,
  initialSchema,
  record,
  TRANSFORM_DEFAULTS,
} from "./transform-config";
import { type Config, Field, fields, Repeat, SchemaEditor, useLabel } from "./transform-fields";
import { ChoiceSetting, Group, Hint, IssueText, Nested } from "./node-fields";
import { SourceSetting } from "./path-fields";
import { TextareaField } from "@/shared/ui";

function rows(props: SettingsProps, name: string) {
  return {
    name,
    values: props.settings[name],
    set: (value: unknown[]) => props.onChange({ ...props.settings, [name]: value }),
  };
}
function paths(props: SettingsProps, name: string) {
  return (
    <Repeat
      {...rows(props, name)}
      initial={[]}
      render={(row, save) => <Field name="path" kind="path" value={row} set={save} />}
    />
  );
}

function GroupFields(props: SettingsProps) {
  const { node, settings, onChange } = props;
  const field = fields(settings, onChange);
  const text = useLabel();
  switch (node.type) {
    case "sort":
      return (
        <Repeat
          {...rows(props, "keys")}
          initial={initialSort}
          render={(row, save) => {
            const key = fields(record(row), save);
            return (
              <>
                {key("path", "path")}
                {key("kind", ["number", "string", "boolean"])}
                {key("descending", "flag")}
                {key("nulls_first", "flag")}
              </>
            );
          }}
        />
      );
    case "remove_duplicates":
      return (
        <>
          {paths(props, "keys")}
          {byMark(settings) ? null : field("last", "flag")}
          {field("persistent", "flag")}
          {settings.persistent ? (
            <ChoiceSetting
              label={text("keepItems")}
              hint={byMark(settings) ? text(`${settings.mode}Hint`) : undefined}
              value={String(settings.mode ?? "seen")}
              options={["seen", "higher", "later"].map((value) => ({ value, label: text(value) }))}
              onChange={(mode) => onChange({ ...settings, mode })}
            />
          ) : null}
        </>
      );
    case "limit":
      return (
        <>
          {field("limit", "number")}
          {field("last", "flag")}
        </>
      );
    case "summarize":
      return (
        <>
          {paths(props, "groups")}
          <Repeat
            {...rows(props, "metrics")}
            initial={{ ...initialMetric, target: "" }}
            render={(row, save) => {
              const metric = fields(record(row), save);
              return (
                <>
                  {metric("operation", ["count", "sum", "average", "min", "max"])}
                  {record(row).operation !== "count" ? metric("path", "path") : null}
                  {metric("target")}
                </>
              );
            }}
          />
        </>
      );
    case "edit_fields":
      return (
        <>
          {field("keep", "flag")}
          <Repeat
            {...rows(props, "fields")}
            initial={initialAssignment}
            render={(row, save) => {
              const key = fields(record(row), save);
              return (
                <>
                  {key("action", ["copy", "rename", "remove", "set"])}
                  {record(row).action === "set" ? key("value", "json") : key("path", "path")}
                  {record(row).action !== "remove" ? key("target") : null}
                </>
              );
            }}
          />
        </>
      );
    default:
      return null;
  }
}

function OtherFields(props: SettingsProps) {
  const label = useLabel();
  const { node, settings, onChange } = props;
  const field = fields(settings, onChange);
  if (node.type === "merge" || node.type === "compare_datasets") {
    const merge = node.type === "merge";
    return (
      <>
        {field("a_path", "path")}
        {field("b_path", "path")}
        {merge ? field("join", ["append", "inner", "left", "full"]) : null}
        {settings.join !== "append" ? (
          <>
            {field("a_key", "path")}
            {field("b_key", "path")}
            {merge ? field("duplicates", ["error", "all", "first"]) : paths(props, "fields")}
          </>
        ) : null}
        {settings.duplicates === "all" ? <Hint>{label("fanout")}</Hint> : null}
      </>
    );
  }
  if (node.type === "code")
    return (
      <>
        {field("mode", ["item", "batch"])}
        <TextareaField
          label={label("code")}
          description={label("codeHint")}
          rows={10}
          spellCheck={false}
          value={String(settings.code ?? "")}
          onChange={(event) => onChange({ ...settings, code: event.target.value })}
        />
        <SchemaEditor
          value={settings.output_schema}
          set={(value) => onChange({ ...settings, output_schema: value })}
        />
      </>
    );
  if (!("path" in (TRANSFORM_DEFAULTS[node.type] ?? {}))) return null;
  return (
    <>
      {field("path", "path")}
      {field("target")}
      {node.type === "aggregate" ? <Hint>{label("aggregateHint")}</Hint> : field("keep", "flag")}
      {node.type === "date_time" ? (
        <>
          {field("timezone")}
          {field("destination")}
          {field("seconds", "number")}
          {field("format")}
        </>
      ) : null}
      {node.type === "html" ? (
        <>
          {field("selector")}
          {field("attribute")}
          {field("many", "flag")}
        </>
      ) : null}
      {["xml", "markdown"].includes(node.type) ? (
        <>
          {field("reverse", "flag")}
          <Hint>{label(node.type + "Hint")}</Hint>
        </>
      ) : null}
    </>
  );
}

export function TransformSettings(props: SettingsProps) {
  const defaults = TRANSFORM_DEFAULTS[props.node.type] ?? {};
  const draft = { ...props, settings: { ...defaults, ...props.settings } };
  return (
    <>
      {defaults.source ? <SourceSetting {...draft} /> : null}
      <GroupFields {...draft} />
      <OtherFields {...draft} />
      {Object.keys(defaults)
        .filter((key) => key !== "source")
        .map((key) => (
          <IssueText key={key} issue={props.issueOf(key)} />
        ))}
    </>
  );
}

function ModelRules({ config, update }: { config: Config; update: (v: Config) => void }) {
  const label = useLabel();
  const { t } = useTranslation();
  const field = fields(config, update);
  return (
    <>
      <Repeat
        name="choices"
        values={config.choices}
        initial={{
          provider: "",
          model: "",
          rule: { path: [], kind: "string", operator: "eq", value: "" },
        }}
        set={(choices) => update({ ...config, choices })}
        render={(raw, save) => {
          const choice = record(raw);
          const rule = fields(record(choice.rule), (next) => save({ ...choice, rule: next }));
          return (
            <>
              {rule("path", "path")}
              {rule("value")}
              <Group label={t("workflows.fields.model")}>
                <ModelChoiceFields
                  value={{
                    provider: String(choice.provider ?? ""),
                    model: String(choice.model ?? ""),
                  }}
                  emptyLabel={label("selectModel")}
                  onCommit={(model) => save({ ...choice, ...model })}
                />
              </Group>
            </>
          );
        }}
      />
      {field("fallback", "flag")}
    </>
  );
}

export function StructuredSettings(props: SettingsProps) {
  const label = useLabel();
  const { settings, onChange } = props;
  const config = record(settings.structured);
  const update = (v: Config) => onChange({ ...settings, structured: v });
  const field = fields(config, update);
  const useSource = Boolean(config.source);
  return (
    <>
      <Field
        name="structured"
        kind="flag"
        value={settings.structured}
        set={(on) => {
          if (on)
            update({
              output_schema: initialSchema,
              strategy: "prompt",
              mode: "batch",
              fallback: true,
            });
          else {
            const next = { ...settings };
            delete next.structured;
            onChange(next);
          }
        }}
      />
      {settings.structured ? (
        <Nested>
          <Hint>{label("promptHint")}</Hint>
          {field("strategy", ["prompt", "native"])}
          <SchemaEditor
            value={config.output_schema}
            set={(output_schema) => update({ ...config, output_schema })}
          />
          <Field
            name="withSource"
            kind="flag"
            value={useSource}
            set={(enabled) => {
              if (enabled) update({ ...config, source: { node_key: "", port: "out", path: [] } });
              else
                update({
                  output_schema: config.output_schema,
                  strategy: config.strategy,
                  mode: "batch",
                });
            }}
          />
          {useSource ? (
            <>
              <SourceSetting {...props} settings={config} onChange={update} />
              <Field
                name="mode"
                choices={["item", "batch"]}
                value={config.mode}
                set={(mode) =>
                  update({ ...config, mode, choices: [], fallback: true, correlation: null })
                }
              />
              {config.mode === "batch" ? (
                <>
                  <Field
                    name="matchKeys"
                    kind="flag"
                    value={config.correlation != null}
                    set={(on) => update({ ...config, correlation: on ? "id" : null, rows: "rows" })}
                  />
                  {config.correlation != null ? (
                    <>
                      {field("correlation")}
                      {field("rows")}
                    </>
                  ) : null}
                </>
              ) : null}
              {config.mode === "item" && settings.mode !== "use" ? (
                <ModelRules config={config} update={update} />
              ) : null}
            </>
          ) : null}
          <IssueText issue={props.issueOf("structured")} />
        </Nested>
      ) : null}
    </>
  );
}
