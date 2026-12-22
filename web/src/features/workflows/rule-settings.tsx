"use client";

import { useTranslation } from "react-i18next";

import type { FilterSettings, Path, Rule } from "@/shared/api";

import { useLeaveSetting } from "./field-issues";
import { FilterPreview } from "./filter-preview";
import { STARTER_SETTINGS } from "./graph";
import {
  ChoiceSetting,
  Group,
  IssueText,
  NumberSetting,
  PlainSetting,
  RowList,
} from "./node-fields";
import type { SettingsProps } from "./node-settings";
import { PathSetting, SourceSetting } from "./path-fields";

const NEW_RULE: Rule = { kind: "number", operator: "ge", value: 0, path: [] };

function initial(kind: string) {
  if (kind === "number") return 0;
  if (kind === "boolean") return false;
  return kind === "presence" ? null : "";
}

function useLabel() {
  const { t } = useTranslation();
  return (key: string) => t("workflows.filter." + key, { defaultValue: key });
}

function Operand({ rule, update }: { rule: Rule; update: (patch: Partial<Rule>) => void }) {
  const label = useLabel();
  if (rule.kind === "boolean")
    return (
      <ChoiceSetting
        label={label("value")}
        value={String(rule.value)}
        options={["true", "false"].map((value) => ({ value, label: label(value) }))}
        onChange={(value) => update({ value: value === "true" })}
      />
    );
  if (rule.kind === "number")
    return (
      <NumberSetting
        label={label("value")}
        value={rule.value}
        onChange={(value) => update({ value })}
      />
    );
  if (rule.kind === "string")
    return (
      <PlainSetting
        label={label("value")}
        value={rule.value}
        onChange={(value) => update({ value })}
      />
    );
  return null;
}

/** One typed comparison on a field of an item. Used by Filter and by each branch of a Switch. */
export function RuleFields({
  rule,
  change,
  operators,
}: {
  rule: Rule;
  change: (next: Rule) => void;
  operators: Record<string, string[]>;
}) {
  const label = useLabel();
  const leave = useLeaveSetting();
  const update = (patch: Partial<Rule>) => change({ ...rule, ...patch });
  const options = (values: string[]) => values.map((value) => ({ value, label: label(value) }));
  return (
    <div className="flex flex-col gap-3" onBlur={() => leave("rules")}>
      <PathSetting
        label={label("field")}
        kind={rule.kind}
        path={rule.path}
        onChange={(path: Path) => update({ path })}
      />
      <div className="grid grid-cols-2 gap-2">
        <ChoiceSetting
          label={label("type")}
          value={rule.kind}
          options={options(Object.keys(operators))}
          onChange={(kind) =>
            update({ kind, operator: operators[kind]?.[0] ?? "", value: initial(kind) })
          }
        />
        <ChoiceSetting
          label={label("operator")}
          value={rule.operator}
          options={options(operators[rule.kind] ?? [])}
          onChange={(operator) => update({ operator })}
        />
      </div>
      <Operand rule={rule} update={update} />
    </div>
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
  const label = useLabel();
  const operators = node.definition?.operators ?? {};
  const source = (settings as FilterSettings).source;
  const linked =
    source.path.length === 1 &&
    Boolean(
      upstream
        ?.find((n) => n.key === source.node_key)
        ?.definition?.collection_fields.includes(String(source.path[0])),
    );
  return (
    <>
      <SourceSetting {...props} />
      <ChoiceSetting
        label={label("match")}
        value={String((settings as FilterSettings).match ?? "all")}
        options={["all", "any"].map((value) => ({ value, label: label(value) }))}
        onChange={(match) => onChange({ ...settings, match })}
      />
      <Group label={label("rules")}>
        <RowList
          items={settings.rules}
          blank={NEW_RULE}
          addLabel={label("add")}
          onChange={(rules) => onChange({ ...settings, rules })}
          render={(rule, change) => (
            <RuleFields rule={rule} change={change} operators={operators} />
          )}
        />
        <IssueText issue={issueOf("rules")} />
      </Group>
      <FilterPreview settings={input.settings as FilterSettings} linked={linked} />
    </>
  );
}
