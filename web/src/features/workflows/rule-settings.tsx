"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useLeaveSetting } from "./field-issues";
import type { SettingsProps } from "./node-settings";

import type { Path, Rule, FilterSettings } from "@/shared/api";
import { STARTER_SETTINGS } from "./graph";
import { FilterPreview } from "./filter-preview";
const control = "w-full rounded-control border border-border bg-surface px-2 py-1.5 text-sm";

// Backslash escapes dots and numeric object keys. Plain digits address array positions.
export function parsePath(text: string): Path {
  if (!text) return [];
  const path: Path = [];
  let key = "";
  let escaped = false;
  for (let i = 0; i <= text.length; i++) {
    const char = text[i];
    if (char === undefined || char === ".") {
      path.push(!escaped && /^\d+$/.test(key) ? Number(key) : key);
      key = "";
      escaped = false;
    } else if (char === "\\" && i + 1 < text.length) {
      escaped = true;
      key += text[++i];
    } else key += char;
  }
  return path;
}

function display(path: Path) {
  return path
    .map((key) => {
      if (typeof key === "number") return String(key);
      return /^\d+$/.test(key) ? "\\" + key : key.replace(/[.\\]/g, "\\$&");
    })
    .join(".");
}

function initial(kind: string) {
  if (kind === "number") return 0;
  if (kind === "boolean") return false;
  return kind === "presence" ? null : "";
}

function useLabels() {
  const { t } = useTranslation();
  const label = (key: string) => t("workflows.filter." + key, { defaultValue: key });
  const choices = (values: string[]) =>
    values.map((x) => (
      <option key={x} value={x}>
        {label(x)}
      </option>
    ));

  return { label, choices };
}

type ChangeRule = (patch: Partial<Rule>) => void;

function Operand({ rule, update }: { rule: Rule; update: ChangeRule }) {
  const { label, choices } = useLabels();
  return (
    <>
      {rule.kind === "boolean" ? (
        <select
          className={control}
          aria-label={label("value")}
          value={String(rule.value)}
          onChange={(e) => update({ value: e.target.value === "true" })}
        >
          {choices(["true", "false"])}
        </select>
      ) : null}
      {["number", "string"].includes(rule.kind) ? (
        <input
          aria-label={label("value")}
          className={control}
          type={rule.kind === "number" ? "number" : "text"}
          value={String(rule.value ?? "")}
          onChange={(e) =>
            update({
              value:
                rule.kind === "number" && e.target.value !== ""
                  ? e.target.valueAsNumber
                  : e.target.value,
            })
          }
        />
      ) : null}
    </>
  );
}

function OperatorFields({
  rule,
  operators,
  update,
}: {
  rule: Rule;
  operators: Record<string, string[]>;
  update: ChangeRule;
}) {
  const { label, choices } = useLabels();
  return (
    <>
      <select
        className={control}
        aria-label={label("type")}
        value={rule.kind}
        onChange={(e) => {
          const kind = e.target.value;
          update({ kind, operator: operators[kind]?.[0] ?? "", value: initial(kind) });
        }}
      >
        {choices(Object.keys(operators))}
      </select>
      <select
        className={control}
        aria-label={label("operator")}
        value={rule.operator}
        onChange={(e) => update({ operator: e.target.value })}
      >
        {choices(operators[rule.kind] ?? [])}
      </select>
    </>
  );
}
function PathInput({ path, update }: { path: Path; update: ChangeRule }) {
  const [editing, setEditing] = useState<string | null>(null);
  return (
    <input
      className={control}
      value={editing ?? display(path)}
      onBlur={() => setEditing(null)}
      onChange={(event) => {
        setEditing(event.target.value);
        update({ path: parsePath(event.target.value) });
      }}
    />
  );
}

function RuleField({
  rule,
  i,
  rules,
  change,
  operators,
}: {
  rule: Rule;
  i: number;
  rules: Rule[];
  change: (next: Rule[]) => void;
  operators: Record<string, string[]>;
}) {
  const { label } = useLabels();
  const leave = useLeaveSetting();
  const update: ChangeRule = (patch) =>
    change(rules.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <fieldset
      onBlur={() => leave("rules")}
      className="flex flex-col gap-2 rounded-control border border-border p-3"
    >
      <legend>
        {label("rule")} {i + 1}
      </legend>
      <label>
        {label("field")}
        <PathInput path={rule.path} update={update} />
      </label>
      <OperatorFields rule={rule} operators={operators} update={update} />
      <Operand rule={rule} update={update} />
      {rules.length > 1 ? (
        <button type="button" onClick={() => change(rules.filter((_, j) => j !== i))}>
          {label("remove")}
        </button>
      ) : null}
    </fieldset>
  );
}

function SourceField({ settings, variables, onChange }: SettingsProps) {
  const { label, choices } = useLabels();
  const leave = useLeaveSetting();
  const source = (settings as FilterSettings).source;
  const sourcePath = source.node_key ? [source.node_key, ...source.path] : [];
  return (
    <>
      <label>
        {label("source")}
        <input
          className={control}
          list="workflow-array-path"
          defaultValue={display(sourcePath)}
          onBlur={() => leave("source")}
          onChange={(event) => {
            const [key, ...path] = parsePath(event.target.value);
            onChange({ ...settings, source: { node_key: String(key ?? ""), port: "out", path } });
          }}
        />
      </label>
      <datalist id="workflow-array-path">
        {variables.map((variable) => (
          <option key={variable} value={variable} />
        ))}
      </datalist>
      <p className="text-xs text-muted">{label("hint")}</p>
      <label>
        {label("match")}
        <select
          className={control}
          value={String(settings.match)}
          onChange={(e) => onChange({ ...settings, match: e.target.value })}
        >
          {choices(["all", "any"])}
        </select>
      </label>
    </>
  );
}

// Drafts are saved even when the operator has not finished configuring a rule.
export function draftFields(settings: SettingsProps["settings"]) {
  const defaults = STARTER_SETTINGS.filter as FilterSettings;
  const { source, rules } = settings as Partial<FilterSettings>;
  return {
    ...settings,
    source: Array.isArray(source?.path) ? source : defaults.source,
    rules: Array.isArray(rules)
      ? rules.map((rule) => (Array.isArray(rule?.path) ? rule : defaults.rules[0]!))
      : defaults.rules,
  };
}

export function RuleSettings(input: SettingsProps) {
  const props = { ...input, settings: draftFields(input.settings) };
  const { node, settings, upstream, onChange, issueOf } = props;
  const { label } = useLabels();
  const operators = node.definition?.operators ?? {};
  const source = (settings as FilterSettings).source;
  const rules = settings.rules as Rule[];
  const linked =
    source.path.length === 1 &&
    Boolean(
      upstream
        ?.find((n) => n.key === source.node_key)
        ?.definition?.collection_fields.includes(String(source.path[0])),
    );
  const change = (next: Rule[]) => onChange({ ...settings, rules: next });

  return (
    <>
      <SourceField {...props} />
      {rules.map((rule, i) => (
        <RuleField key={i} rule={rule} i={i} rules={rules} change={change} operators={operators} />
      ))}
      {["source", "rules"].map((key) => (
        <span className="text-xs text-danger" key={key}>
          {issueOf(key).message}
        </span>
      ))}
      <button
        type="button"
        className={control}
        onClick={() => change([...rules, { kind: "number", operator: "ge", value: 0, path: [] }])}
      >
        {label("add")}
      </button>
      <FilterPreview settings={input.settings as FilterSettings} linked={linked} />
    </>
  );
}
