"use client";

import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useApps } from "@/features/apps";
import { ModelChoiceFields } from "@/features/providers";
import {
  listKnowledgeBasesOptions,
  listMcpServersOptions,
  listRerankProvidersOptions,
  listToolImportsOptions,
  listToolPluginsOptions,
  type ModelChoiceBody,
} from "@/shared/api";
import { CheckboxField, Input } from "@/shared/ui";

import { TransformSettings, StructuredSettings } from "./transform-settings";
import { ControlSettings, EngineSettings, ErrorTriggerSetting } from "./control-settings";
import { ResourceSettings } from "./resource-settings";
import { LIMITS, OPERATORS } from "./checks";
import type { FieldIssue } from "./field-issues";
import { RuleSettings } from "./rule-settings";
import { canFail, type GraphNode, type NodeKind } from "./graph";
import {
  ChoiceSetting,
  FlagSetting,
  NumberSetting,
  Row,
  RowList,
  TextSetting,
} from "./node-fields";
import { SendSettings } from "./send-settings";
import { workflowToolChoices } from "./tool-names";

type Settings = Record<string, unknown>;

export type SettingsProps = {
  node: GraphNode;
  settings: Settings;
  variables: string[];
  upstream?: GraphNode[];
  /** Each setting's problem as its field shows it. */
  issueOf: (setting: string) => FieldIssue;
  onChange: (settings: Settings) => void;
  /** Distinguishes nested settings (a For-each step) from the node's own, for editor state. */
  path?: string;
};

/** The settings form of one node type (spec P4-06, item 3). */
export function NodeSettings(props: SettingsProps) {
  const Form = props.node.definition?.form === "rules" ? RuleSettings : FORMS[props.node.type];
  return (
    <div className="flex flex-col gap-4">
      <Form {...props} />
      {props.node.type === "start" ? <ErrorTriggerSetting {...props} /> : null}
      {["llm", "agent"].includes(props.node.type) ? <StructuredSettings {...props} /> : null}
      {!props.path ? <EngineSettings {...props} /> : null}
      {/* A For-each step has no retry or error branch of its own: the For-each decides per item. */}
      {canFail(props.node.type) && !props.path ? <FailureSettings {...props} /> : null}
    </div>
  );
}

function setterOf(props: SettingsProps) {
  return (name: string, value: unknown) => props.onChange({ ...props.settings, [name]: value });
}

function text(props: SettingsProps, name: string, label: string, multiline = false) {
  const set = setterOf(props);
  return (
    <TextSetting
      key={name}
      inputKey={`${props.node.key}:${props.path ?? ""}:${name}`}
      label={label}
      value={props.settings[name]}
      variables={props.variables}
      onChange={(value) => set(name, value)}
      multiline={multiline}
      issue={props.issueOf(name)}
    />
  );
}

function StartSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  const inputs =
    (props.settings.inputs as { properties?: Record<string, { title?: string }> }) ?? {};
  const fields = Object.entries(inputs.properties ?? {}).map(([name, field]) => ({
    name,
    label: field.title ?? "",
  }));
  const schedule = props.settings.schedule as Settings | undefined;
  return (
    <>
      <Row
        label={t("workflows.start.inputs")}
        hint={t("workflows.start.inputsHint")}
        issue={props.issueOf("inputs")}
      >
        <RowList
          items={fields}
          blank={{ name: "", label: "" }}
          onChange={(rows) =>
            set(
              "inputs",
              rows.length
                ? {
                    type: "object",
                    properties: Object.fromEntries(
                      rows.map((row) => [
                        row.name,
                        { type: "string", title: row.label || row.name },
                      ]),
                    ),
                  }
                : undefined,
            )
          }
          render={(row, change) => (
            <div className="grid grid-cols-2 gap-2">
              <Input
                aria-label={t("workflows.start.fieldName")}
                placeholder={t("workflows.start.fieldName")}
                value={row.name}
                onChange={(event) => change({ ...row, name: event.target.value })}
              />
              <Input
                aria-label={t("workflows.start.fieldLabel")}
                placeholder={t("workflows.start.fieldLabel")}
                value={row.label}
                onChange={(event) => change({ ...row, label: event.target.value })}
              />
            </div>
          )}
        />
      </Row>
      <CheckboxField
        label={t("workflows.start.schedule")}
        checked={Boolean(schedule)}
        onCheckedChange={(on) =>
          set(
            "schedule",
            on
              ? {
                  cron: "0 8 * * *",
                  timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
                  missed: "once",
                  skip_if_running: true,
                }
              : undefined,
          )
        }
      />
      {schedule ? <ScheduleSettings schedule={schedule} {...props} /> : null}
      <FlagSetting
        label={t("workflows.start.webhook")}
        value={props.settings.webhook}
        onChange={(on) => set("webhook", on || undefined)}
      />
    </>
  );
}

const PRESETS = ["0 8 * * *", "0 8 * * 1-5", "0 * * * *"];
const PRESET_KEYS = ["0", "1", "2"] as const;

function ScheduleSettings(props: SettingsProps & { schedule: Settings }) {
  const { t } = useTranslation();
  const set = setterOf(props);
  const change = (name: string, value: unknown) =>
    set("schedule", { ...props.schedule, [name]: value });
  return (
    <div className="flex flex-col gap-3 rounded-control border border-border p-3">
      <ChoiceSetting
        label={t("workflows.start.preset")}
        value={PRESETS.includes(String(props.schedule.cron)) ? props.schedule.cron : null}
        options={PRESETS.map((cron, index) => ({
          value: cron,
          label: t(`workflows.start.presets.${PRESET_KEYS[index] ?? "0"}`),
        }))}
        onChange={(cron) => change("cron", cron)}
      />
      <Row
        label={t("workflows.start.cron")}
        hint={t("workflows.start.cronHint")}
        issue={props.issueOf("schedule")}
      >
        <Input
          value={String(props.schedule.cron ?? "")}
          onChange={(event) => change("cron", event.target.value)}
          className="font-mono"
        />
      </Row>
      <Row label={t("workflows.start.timezone")}>
        <Input
          value={String(props.schedule.timezone ?? "")}
          onChange={(event) => change("timezone", event.target.value)}
        />
      </Row>
      <ChoiceSetting
        label={t("workflows.start.missed")}
        value={props.schedule.missed ?? "once"}
        options={[
          { value: "once", label: t("workflows.start.missedOnce") },
          { value: "skip", label: t("workflows.start.missedSkip") },
        ]}
        onChange={(value) => change("missed", value)}
      />
      <FlagSetting
        label={t("workflows.start.skipIfRunning")}
        value={props.schedule.skip_if_running ?? true}
        onChange={(value) => change("skip_if_running", value)}
      />
    </div>
  );
}

function ModelSetting(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  const model = (props.settings.model as ModelChoiceBody | undefined) ?? {
    provider: null,
    model: null,
  };
  return (
    <Row label={t("workflows.fields.model")} issue={props.issueOf("model")}>
      <ModelChoiceFields
        key={`${props.node.key}:${props.path ?? ""}:model`}
        value={model}
        emptyLabel={t("model.none")}
        onCommit={(choice) => set("model", choice)}
      />
    </Row>
  );
}

function AgentSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  const apps = useApps();
  const agentId = typeof props.settings.agent_id === "string" ? props.settings.agent_id : "";
  const mode = props.settings.mode === "define" ? "define" : "use";
  return (
    <>
      <ChoiceSetting
        label={t("workflows.agent.source")}
        issue={props.issueOf("mode")}
        value={mode}
        options={[
          { value: "use", label: t("workflows.agent.use") },
          { value: "define", label: t("workflows.agent.define") },
        ]}
        onChange={(value) => set("mode", value)}
      />
      {mode === "use" ? (
        <ChoiceSetting
          label={t("workflows.agent.agent")}
          issue={props.issueOf("agent_id")}
          value={agentId || null}
          options={(apps.data ?? []).map((app) => ({ value: app.id, label: app.name }))}
          onChange={(value) => set("agent_id", value)}
        />
      ) : (
        <>
          <ModelSetting {...props} />
          {text(props, "instructions", t("workflows.fields.instructions"), true)}
          <ToolsSetting {...props} />
        </>
      )}
      {text(props, "message", t("workflows.fields.message"), true)}
    </>
  );
}

function ToolsSetting(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  const tools = (props.settings.tools as { name: string; mode: string }[] | undefined) ?? [];
  return (
    <Row label={t("workflows.agent.tools")} issue={props.issueOf("tools")}>
      <RowList
        items={tools}
        blank={{ name: "", mode: "allow" }}
        onChange={(rows) => set("tools", rows)}
        render={(row, change) => (
          <>
            <ToolNameInput value={row.name} onChange={(name) => change({ ...row, name })} />
            <CheckboxField
              label={t("workflows.tool.needsApproval")}
              checked={row.mode === "approval"}
              onCheckedChange={(on) => change({ ...row, mode: on ? "approval" : "allow" })}
            />
          </>
        )}
      />
    </Row>
  );
}

function ToolNameInput({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const { t } = useTranslation();
  const plugins = useQuery(listToolPluginsOptions());
  const imports = useQuery(listToolImportsOptions());
  const servers = useQuery(listMcpServersOptions());
  const choices = workflowToolChoices(plugins.data ?? [], imports.data ?? [], servers.data ?? []);
  return (
    <>
      <Input
        list="workflow-tool-names"
        aria-label={t("workflows.tool.tool")}
        placeholder={t("workflows.tool.tool")}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="font-mono"
      />
      <datalist id="workflow-tool-names">
        {choices.map((choice) => (
          <option key={choice.name} value={choice.name} label={choice.from} />
        ))}
      </datalist>
    </>
  );
}

function LlmSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  return (
    <>
      <ModelSetting {...props} />
      {text(props, "instructions", t("workflows.fields.instructions"), true)}
      {text(props, "message", t("workflows.fields.message"), true)}
      {props.settings.structured ? null : (
        <FlagSetting
          label={t("workflows.llm.json")}
          value={props.settings.json}
          onChange={(on) => set("json", on)}
        />
      )}
    </>
  );
}

type ArgRow = { id: number; name: string; value: string };

function rowsFromArguments(raw: unknown): ArgRow[] {
  return Object.entries((raw as Record<string, string> | undefined) ?? {}).map(
    ([name, value], id) => ({ id, name, value }),
  );
}

function argumentsFromRows(rows: ArgRow[]): Record<string, string> {
  const result: Record<string, string> = {};
  for (const row of rows) {
    if (row.name && !(row.name in result)) result[row.name] = row.value;
  }
  return result;
}

function ToolArguments(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  // Keep rows in local state with stable IDs so empty or temporarily colliding names
  // do not collapse rows, and removing an earlier row does not shift later Lexical editors.
  const [rows, setRows] = useState<ArgRow[]>(() => rowsFromArguments(props.settings.arguments));
  const nextId = useRef(rows.length);
  const update = (next: ArgRow[]) => {
    setRows(next);
    set("arguments", argumentsFromRows(next));
  };
  return (
    <Row label={t("workflows.tool.arguments")} issue={props.issueOf("arguments")}>
      <p className="text-xs text-muted">{t("workflows.tool.argumentsHint")}</p>
      <RowList
        items={rows}
        keyOf={(row) => row.id}
        blank={() => {
          const id = nextId.current;
          nextId.current += 1;
          return { id, name: "", value: "" };
        }}
        onChange={update}
        render={(row, change) => (
          <>
            <Input
              aria-label={t("workflows.tool.argument")}
              placeholder={t("workflows.tool.argument")}
              value={row.name}
              onChange={(event) => change({ ...row, name: event.target.value })}
              className="font-mono"
            />
            <TextSetting
              inputKey={`${props.node.key}:${props.path ?? ""}:arg:${row.id}`}
              label={t("workflows.tool.value")}
              value={row.value}
              variables={props.variables}
              onChange={(value) => change({ ...row, value })}
            />
          </>
        )}
      />
    </Row>
  );
}

function ToolSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  return (
    <>
      <Row label={t("workflows.tool.tool")} issue={props.issueOf("tool")}>
        <ToolNameInput
          value={String(props.settings.tool ?? "")}
          onChange={(name) => set("tool", name)}
        />
      </Row>
      <ToolArguments key={`${props.node.key}:${props.path ?? ""}`} {...props} />
      <FlagSetting
        label={t("workflows.tool.needsApproval")}
        value={props.settings.mode === "approval"}
        onChange={(on) => set("mode", on ? "approval" : "allow")}
      />
    </>
  );
}

function KnowledgeSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  const bases = useQuery(listKnowledgeBasesOptions());
  const rerankProviders = useQuery(listRerankProvidersOptions());
  const chosen = new Set((props.settings.knowledge_base_ids as string[] | undefined) ?? []);
  const method = (props.settings.method as string | undefined) ?? "hybrid";
  const rerankEnabled = props.settings.rerank_enabled === true;
  const providerList = rerankProviders.data ?? [];
  const selectedProvider = (props.settings.rerank_provider as string | undefined) ?? "";
  const placeholder =
    providerList.find((item) => item.name === selectedProvider)?.model_placeholder ??
    "cohere/rerank-v3.5";
  const rawThreshold = props.settings.score_threshold;

  return (
    <>
      <Row label={t("workflows.knowledge.bases")} issue={props.issueOf("knowledge_base_ids")}>
        {(bases.data ?? []).map((base) => (
          <CheckboxField
            key={base.id}
            label={base.name}
            checked={chosen.has(base.id)}
            onCheckedChange={(on) => {
              const next = new Set(chosen);
              if (on) next.add(base.id);
              else next.delete(base.id);
              set("knowledge_base_ids", [...next]);
            }}
          />
        ))}
      </Row>
      {text(props, "query", t("workflows.knowledge.query"))}
      <ChoiceSetting
        label={t("knowledge.method")}
        issue={props.issueOf("method")}
        value={method}
        options={[
          { value: "hybrid", label: t("knowledge.methods.hybrid") },
          { value: "vector", label: t("knowledge.methods.vector") },
          { value: "full_text", label: t("knowledge.methods.full_text") },
        ]}
        onChange={(value) => set("method", value)}
      />
      {method === "hybrid" ? (
        <>
          <ChoiceSetting
            label={t("knowledge.fusionMode")}
            issue={props.issueOf("fusion_mode")}
            value={props.settings.fusion_mode ?? "rrf"}
            options={[
              { value: "rrf", label: t("knowledge.fusionModes.rrf") },
              { value: "weighted", label: t("knowledge.fusionModes.weighted") },
            ]}
            onChange={(value) => set("fusion_mode", value)}
          />
          <NumberSetting
            label={t("knowledge.vectorWeight")}
            value={props.settings.vector_weight ?? 0.7}
            min={0}
            max={1}
            step={0.05}
            onChange={(value) => set("vector_weight", value)}
            issue={props.issueOf("vector_weight")}
          />
        </>
      ) : null}
      <NumberSetting
        label={t("workflows.knowledge.topK")}
        value={props.settings.top_k ?? 5}
        min={1}
        max={LIMITS.topK}
        onChange={(value) => set("top_k", value)}
        issue={props.issueOf("top_k")}
      />
      <Row
        label={t("knowledge.scoreThreshold")}
        hint={t("knowledge.scoreThresholdHint")}
        issue={props.issueOf("score_threshold")}
      >
        <Input
          type="number"
          min={0}
          max={1}
          step={0.05}
          value={typeof rawThreshold === "number" ? rawThreshold : ""}
          onChange={(event) => {
            const raw = event.target.value.trim();
            set("score_threshold", raw === "" ? null : Number(raw));
          }}
        />
      </Row>
      <FlagSetting
        label={t("knowledge.rerank")}
        value={rerankEnabled}
        onChange={(on) => {
          if (!on) {
            set("rerank_enabled", false);
            return;
          }
          const defaultProvider =
            selectedProvider || providerList.find((p) => p.configured)?.name || "";
          const defaultModel =
            ((props.settings.rerank_model as string | undefined) ?? "") ||
            providerList.find((p) => p.name === defaultProvider)?.model_placeholder ||
            "";
          props.onChange({
            ...props.settings,
            rerank_enabled: true,
            rerank_provider: defaultProvider || null,
            rerank_model: defaultModel || null,
          });
        }}
      />
      {rerankEnabled ? (
        <>
          <ChoiceSetting
            label={t("knowledge.rerankProvider")}
            issue={props.issueOf("rerank_provider")}
            value={selectedProvider}
            options={providerList.map((item) => ({
              value: item.name,
              label: item.configured
                ? item.label
                : t("model.notConfigured", { provider: item.label }),
            }))}
            onChange={(next) => {
              const nextPlaceholder =
                providerList.find((item) => item.name === next)?.model_placeholder ?? "";
              const existingModel = (props.settings.rerank_model as string | undefined) ?? "";
              props.onChange({
                ...props.settings,
                rerank_provider: next,
                rerank_model: existingModel || nextPlaceholder || null,
              });
            }}
          />
          <Row
            label={t("knowledge.rerankModel")}
            hint={t("knowledge.rerankHint")}
            issue={props.issueOf("rerank_model")}
          >
            <Input
              value={(props.settings.rerank_model as string | undefined) ?? ""}
              placeholder={placeholder}
              onChange={(event) => set("rerank_model", event.target.value)}
            />
          </Row>
        </>
      ) : null}
    </>
  );
}

type Rule = { left: string; operator: string; right?: string };

function ConditionSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  const rules = (props.settings.rules as Rule[] | undefined) ?? [];
  return (
    <>
      <ChoiceSetting
        label={t("workflows.condition.match")}
        issue={props.issueOf("match")}
        value={props.settings.match ?? "all"}
        options={[
          { value: "all", label: t("workflows.condition.all") },
          { value: "any", label: t("workflows.condition.any") },
        ]}
        onChange={(value) => set("match", value)}
      />
      <Row label={t("workflows.condition.rules")} issue={props.issueOf("rules")}>
        <RowList
          items={rules}
          blank={{ left: "", operator: "equals", right: "" }}
          onChange={(rows) => set("rules", rows)}
          render={(rule, change, index) => (
            <>
              <TextSetting
                inputKey={`${props.node.key}:rule:${index}:left`}
                label={t("workflows.condition.left")}
                value={rule.left}
                variables={props.variables}
                onChange={(left) => change({ ...rule, left })}
              />
              <ChoiceSetting
                label={t("workflows.condition.operator")}
                value={rule.operator}
                options={OPERATORS.map((op) => ({
                  value: op,
                  label: t(`workflows.operators.${op}`),
                }))}
                onChange={(operator) => change({ ...rule, operator })}
              />
              {rule.operator.startsWith("is_") ? null : (
                <TextSetting
                  inputKey={`${props.node.key}:rule:${index}:right`}
                  label={t("workflows.condition.right")}
                  value={rule.right ?? ""}
                  variables={props.variables}
                  onChange={(right) => change({ ...rule, right })}
                />
              )}
            </>
          )}
        />
      </Row>
    </>
  );
}

function ForEachSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  const step = (props.settings.step as { type: NodeKind; settings: Settings } | undefined) ?? {
    type: "llm" as NodeKind,
    settings: {},
  };
  const inner: GraphNode = { ...props.node, type: step.type, settings: step.settings };
  return (
    <>
      <TextSetting
        inputKey={`${props.node.key}:${props.path ?? ""}:list`}
        label={t("workflows.forEach.list")}
        hint={t("workflows.forEach.listHint", {
          example: "{{jobs.json.items}}",
          interpolation: { escapeValue: false },
        })}
        value={props.settings.list}
        variables={props.variables.filter((name) => name.includes("."))}
        onChange={(value) => set("list", value)}
        issue={props.issueOf("list")}
      />
      <ChoiceSetting
        label={t("workflows.forEach.onFailure")}
        issue={props.issueOf("on_failure")}
        value={props.settings.on_failure ?? "stop"}
        options={[
          { value: "stop", label: t("workflows.forEach.stop") },
          { value: "skip", label: t("workflows.forEach.skip") },
        ]}
        onChange={(value) => set("on_failure", value)}
      />
      <ChoiceSetting
        label={t("workflows.forEach.step")}
        issue={props.issueOf("step")}
        value={step.type}
        options={(["agent", "llm", "tool"] as const).map((kind) => ({
          value: kind,
          label: t(`workflows.nodes.${kind}`),
        }))}
        onChange={(kind) => set("step", { type: kind, settings: {} })}
      />
      <div className="flex flex-col gap-4 rounded-control border border-border p-3">
        <NodeSettings
          node={inner}
          settings={step.settings}
          path={`step:${step.type}`}
          variables={["item", "index", ...props.variables]}
          issueOf={(name) => props.issueOf(`step.${name}`)}
          onChange={(settings) => set("step", { type: step.type, settings })}
        />
      </div>
    </>
  );
}

/** Repeat one step until rules on its result hold, pausing between rounds (spec P4-10). */
function LoopSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  const step = (props.settings.step as { type: NodeKind; settings: Settings } | undefined) ?? {
    type: "tool" as NodeKind,
    settings: {},
  };
  const inner: GraphNode = { ...props.node, type: step.type, settings: step.settings };
  const until = (props.settings.until as Settings | undefined) ?? { match: "all", rules: [] };
  const untilNode: GraphNode = { ...props.node, type: "condition", settings: until };
  return (
    <>
      <ChoiceSetting
        label={t("workflows.loop.step")}
        issue={props.issueOf("step")}
        value={step.type}
        options={(["tool", "llm", "agent"] as const).map((kind) => ({
          value: kind,
          label: t(`workflows.nodes.${kind}`),
        }))}
        onChange={(kind) => set("step", { type: kind, settings: {} })}
      />
      <div className="flex flex-col gap-4 rounded-control border border-border p-3">
        <NodeSettings
          node={inner}
          settings={step.settings}
          path={`step:${step.type}`}
          variables={["round", ...props.variables]}
          issueOf={(name) => props.issueOf(`step.${name}`)}
          onChange={(settings) => set("step", { type: step.type, settings })}
        />
      </div>
      <Row label={t("workflows.loop.until")} issue={props.issueOf("until")}>
        <p className="text-xs text-muted">
          {t("workflows.loop.untilHint", {
            text: "{{result.text}}",
            json: "{{result.json.status}}",
            round: "{{round}}",
            interpolation: { escapeValue: false },
          })}
        </p>
        <ConditionSettings
          node={untilNode}
          settings={until}
          path="until"
          variables={["result.text", "result.json", "result.answer", "round", ...props.variables]}
          issueOf={() => props.issueOf("until")}
          onChange={(settings) => set("until", settings)}
        />
      </Row>
      <NumberSetting
        label={t("workflows.loop.waitSeconds")}
        value={props.settings.wait_seconds ?? 30}
        min={0}
        max={LIMITS.loopWaitSeconds}
        onChange={(value) => set("wait_seconds", value)}
        issue={props.issueOf("wait_seconds")}
      />
      <NumberSetting
        label={t("workflows.loop.maxRounds")}
        value={props.settings.max_rounds ?? 10}
        min={1}
        max={LIMITS.loopRounds}
        onChange={(value) => set("max_rounds", value)}
        issue={props.issueOf("max_rounds")}
      />
      <ChoiceSetting
        label={t("workflows.loop.onLimit")}
        issue={props.issueOf("on_limit")}
        value={props.settings.on_limit ?? "fail"}
        options={[
          { value: "fail", label: t("workflows.loop.fail") },
          { value: "continue", label: t("workflows.loop.continue") },
        ]}
        onChange={(value) => set("on_limit", value)}
      />
    </>
  );
}

function AskSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  const options = (props.settings.options as { id: string; label: string }[] | undefined) ?? [];
  return (
    <>
      <ChoiceSetting
        label={t("workflows.ask.kind")}
        issue={props.issueOf("kind")}
        value={props.settings.kind ?? "approval"}
        options={(["approval", "confirm", "choose"] as const).map((kind) => ({
          value: kind,
          label: t(`workflows.ask.kinds.${kind}`),
        }))}
        onChange={(kind) => set("kind", kind)}
      />
      {text(props, "message", t("workflows.fields.message"), true)}
      {props.settings.kind === "choose" ? (
        <Row label={t("workflows.ask.options")} issue={props.issueOf("options")}>
          <RowList
            items={options}
            blank={{ id: "", label: "" }}
            onChange={(rows) =>
              set(
                "options",
                rows.map((row) => ({
                  ...row,
                  id: row.id || row.label.toLowerCase().replace(/\W+/g, "_"),
                })),
              )
            }
            render={(row, change) => (
              <Input
                value={row.label}
                onChange={(event) => change({ ...row, label: event.target.value })}
              />
            )}
          />
        </Row>
      ) : null}
      <NumberSetting
        label={t("workflows.ask.waitHours")}
        value={props.settings.wait_hours ?? 24}
        min={1}
        max={LIMITS.waitHours}
        onChange={(value) => set("wait_hours", value)}
        issue={props.issueOf("wait_hours")}
      />
    </>
  );
}

function TemplateSettings(props: SettingsProps) {
  const { t } = useTranslation();
  return text(props, "text", t("workflows.fields.text"), true);
}

type Output = { name: string; value: string };

function EndSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  const outputs = (props.settings.outputs as Output[] | undefined) ?? [];
  return (
    <Row
      label={t("workflows.end.outputs")}
      hint={t("workflows.end.outputsHint")}
      issue={props.issueOf("outputs")}
    >
      <RowList
        items={outputs}
        blank={{ name: "", value: "" }}
        onChange={(rows) => set("outputs", rows)}
        render={(row, change, index) => (
          <>
            <Input
              aria-label={t("workflows.end.name")}
              placeholder={t("workflows.end.name")}
              value={row.name}
              onChange={(event) => change({ ...row, name: event.target.value })}
              className="font-mono"
            />
            <TextSetting
              inputKey={`${props.node.key}:out:${index}`}
              label={t("workflows.tool.value")}
              value={row.value}
              variables={props.variables}
              onChange={(value) => change({ ...row, value })}
            />
          </>
        )}
      />
    </Row>
  );
}

function FailureSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const set = setterOf(props);
  return (
    <div className="flex flex-col gap-3 border-t border-border pt-3">
      <NumberSetting
        label={t("workflows.failure.retry")}
        value={props.settings.retry ?? 0}
        min={0}
        max={LIMITS.retries}
        onChange={(value) => set("retry", value)}
        issue={props.issueOf("retry")}
      />
      <ChoiceSetting
        label={t("workflows.failure.onError")}
        issue={props.issueOf("on_error")}
        value={props.settings.on_error ?? "stop"}
        options={[
          { value: "stop", label: t("workflows.failure.stop") },
          { value: "branch", label: t("workflows.failure.branch") },
        ]}
        onChange={(value) => set("on_error", value)}
      />
    </div>
  );
}

const FORMS: Record<NodeKind, (props: SettingsProps) => React.ReactNode> = {
  edit_fields: TransformSettings,
  date_time: TransformSettings,
  split_out: TransformSettings,
  aggregate: TransformSettings,
  sort: TransformSettings,
  limit: TransformSettings,
  remove_duplicates: TransformSettings,
  summarize: TransformSettings,
  merge: TransformSettings,
  compare_datasets: TransformSettings,
  code: TransformSettings,
  html: TransformSettings,
  markdown: TransformSettings,
  xml: TransformSettings,
  http_request: ResourceSettings,
  extract_from_file: ResourceSettings,
  convert_to_file: ResourceSettings,
  data_table: ResourceSettings,
  compression: ResourceSettings,
  rss_feed_read: ResourceSettings,
  wait: ControlSettings,
  execute_workflow: ControlSettings,
  stop_error: ControlSettings,
  no_op: ControlSettings,
  switch: ControlSettings,
  filter: RuleSettings,
  start: StartSettings,
  agent: AgentSettings,
  llm: LlmSettings,
  tool: ToolSettings,
  knowledge: KnowledgeSettings,
  condition: ConditionSettings,
  for_each: ForEachSettings,
  loop: LoopSettings,
  ask: AskSettings,
  template: TemplateSettings,
  send: SendSettings,
  end: EndSettings,
};
