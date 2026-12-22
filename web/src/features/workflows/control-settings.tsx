"use client";
import { useQuery, useMutation } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  listUnknownActionsOptions,
  reconcileWorkflowActionMutation,
  useApiErrorText,
  type Resolution,
  listWorkflowsOptions,
  listWorkflowVersionsOptions,
  type Rule,
} from "@/shared/api";
import { Button, Input, FormDialog, Field, FieldControl } from "@/shared/ui";
import { ChoiceSetting, FlagSetting, Row, RowList, TextSetting } from "./node-fields";
import type { SettingsProps } from "./node-settings";
import { RuleField, parsePath } from "./rule-settings";

function Child({ settings, onChange, issueOf, variables, node }: SettingsProps) {
  const { t } = useTranslation();
  const choices = useQuery(listWorkflowsOptions()).data ?? [];
  const id = String(settings.workflow_id ?? "");
  const versions =
    useQuery({ ...listWorkflowVersionsOptions({ path: { workflow_id: id } }), enabled: !!id })
      .data ?? [];
  const inputs = Object.entries((settings.inputs ?? {}) as Record<string, string>);
  return (
    <>
      <ChoiceSetting
        label={t("workflows.engine.child")}
        issue={issueOf("workflow_id")}
        value={id}
        options={choices
          .filter((c) => c.published_version)
          .map((c) => ({ label: c.name, value: c.id }))}
        onChange={(workflow_id) =>
          onChange({
            ...settings,
            workflow_id,
            version: choices.find((c) => c.id === workflow_id)?.published_version,
            inputs: {},
          })
        }
      />
      <ChoiceSetting
        label={t("workflows.engine.version")}
        issue={issueOf("version")}
        value={String(settings.version)}
        options={versions.map((v) => ({ label: "v" + v.version, value: String(v.version) }))}
        onChange={(v) => onChange({ ...settings, version: Number(v) })}
      />
      <Row label={t("workflows.engine.inputs")} issue={issueOf("inputs")}>
        <RowList
          items={inputs}
          blank={["", ""] as [string, string]}
          onChange={(rows) => onChange({ ...settings, inputs: Object.fromEntries(rows) })}
          render={([key, value], change, i) => (
            <>
              <Input
                aria-label={t("workflows.engine.key")}
                value={key}
                onChange={(e) => change([e.target.value, value])}
              />
              <TextSetting
                inputKey={node.key + ":" + i}
                label={t("workflows.engine.value")}
                value={value}
                variables={variables}
                onChange={(v) => change([key, v])}
              />
            </>
          )}
        />
      </Row>
    </>
  );
}

type Branch = Rule & { handle: string };
function Branches({ settings, onChange, issueOf, node }: SettingsProps) {
  const { t } = useTranslation();
  const source = settings.source as { node_key: string; port: string; path: (string | number)[] };
  const rules = settings.rules as Branch[];
  const change = (next: Rule[]) => onChange({ ...settings, rules: next });
  const nextHandle = Array.from(
    { length: rules.length + 1 },
    (_, index) => "branch" + (index + 1),
  ).find((h) => rules.every((r) => r.handle !== h));
  return (
    <>
      <Row label={t("workflows.filter.source")} issue={issueOf("source")}>
        <Input
          defaultValue={[source.node_key, ...source.path].join(".")}
          placeholder="start.body.items"
          onChange={(e) => {
            const [key, ...path] = parsePath(e.target.value);
            onChange({ ...settings, source: { ...source, node_key: String(key ?? ""), path } });
          }}
        />
      </Row>
      <Row label={t("workflows.engine.port")}>
        <Input
          value={source.port}
          onChange={(e) => onChange({ ...settings, source: { ...source, port: e.target.value } })}
        />
      </Row>
      <FlagSetting
        label={t("workflows.engine.all")}
        value={settings.all_matches}
        onChange={(all_matches) => onChange({ ...settings, all_matches })}
      />
      <Row
        label={t("workflows.engine.branches")}
        issue={issueOf("rules")}
        hint={t("workflows.engine.fallback")}
      >
        {rules.map((rule, i) => (
          <div key={rule.handle} className="space-y-2">
            <span className="font-mono text-sm">{rule.handle}</span>
            <RuleField
              rule={rule}
              i={i}
              rules={rules}
              change={change}
              operators={node.definition?.operators ?? {}}
            />
          </div>
        ))}
        <Button
          onClick={() =>
            onChange({
              ...settings,
              rules: [
                ...rules,
                { handle: nextHandle, kind: "number", path: [], operator: "ge", value: 0 },
              ],
            })
          }
        >
          {t("workflows.engine.add")}
        </Button>
      </Row>
    </>
  );
}

export function ControlSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const { node, settings, onChange, issueOf, variables } = props;
  switch (node.type) {
    case "execute_workflow":
      return <Child {...props} />;
    case "switch":
      return <Branches {...props} />;
    case "stop_error":
      return (
        <>
          <Row label={t("workflows.engine.code")} issue={issueOf("code")}>
            <Input
              value={String(settings.code ?? "")}
              onChange={(e) => onChange({ ...settings, code: e.target.value })}
            />
          </Row>
          <TextSetting
            label={t("workflows.engine.reason")}
            inputKey={node.key}
            value={settings.message}
            issue={issueOf("message")}
            variables={variables}
            onChange={(message) => onChange({ ...settings, message })}
          />
        </>
      );
    case "wait":
      return (
        <>
          <FlagSetting
            label={t("workflows.engine.absolute")}
            value={settings.until !== undefined}
            onChange={(absolute) => onChange(absolute ? { until: "" } : { seconds: 60 })}
          />
          {settings.until !== undefined ? (
            <Row label={t("workflows.engine.until")} issue={issueOf("until")}>
              <Input
                placeholder="2027-01-01T09:00:00+07:00"
                value={String(settings.until)}
                onChange={(e) => onChange({ until: e.target.value })}
              />
            </Row>
          ) : (
            <Row label={t("workflows.engine.seconds")} issue={issueOf("seconds")}>
              <Input
                type="number"
                min={0}
                value={Number(settings.seconds)}
                onChange={(e) => onChange({ seconds: Number(e.target.value) })}
              />
            </Row>
          )}
        </>
      );
    default:
      return <p className="text-sm text-muted">{t("workflows.engine.pass")}</p>;
  }
}

export function EngineSettings({ node, settings, onChange, issueOf }: SettingsProps) {
  const { t } = useTranslation();
  if (node.type !== "for_each") return null;
  return (
    <>
      <FlagSetting
        label={t("workflows.engine.batch")}
        value={settings.batch_size !== undefined}
        onChange={(batch) => onChange({ ...settings, batch_size: batch ? 1 : undefined })}
      />
      {settings.batch_size !== undefined ? (
        <Row label={t("workflows.engine.size")} issue={issueOf("batch_size")}>
          <Input
            type="number"
            min={1}
            step={1}
            value={Number(settings.batch_size)}
            onChange={(e) => onChange({ ...settings, batch_size: Number(e.target.value) })}
          />
        </Row>
      ) : null}
      <FlagSetting
        label={t("workflows.engine.flatten")}
        value={settings.flatten}
        onChange={(flatten) => onChange({ ...settings, flatten })}
      />
    </>
  );
}

export function WorkflowReconciliation({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const pending = useQuery({
    ...listUnknownActionsOptions({ path: { workflow_id: workflowId } }),
    refetchInterval: 10000,
  });
  const reconcile = useMutation(reconcileWorkflowActionMutation());
  return (
    <>
      {pending.data?.map(({ run_id, key, at }) => (
        <FormDialog
          key={run_id + key}
          variant="secondary"
          label={t("workflows.engine.review") + " · " + key}
          title={t("workflows.engine.review")}
          description={t("workflows.engine.reviewHint")}
          submitLabel={t("workflows.engine.resolve")}
          cancelLabel={t("common.cancel")}
          pending={reconcile.isPending}
          error={reconcile.isError ? errorText(reconcile.error) : null}
          onOpen={() => reconcile.reset()}
          onSubmit={(form, close) => {
            const decision = String(form.get("decision")) as Resolution;
            const reason = String(form.get("reason") ?? "").trim();
            reconcile.mutate(
              { path: { run_id, key }, body: { decision, reason } },
              {
                onSuccess: () => {
                  close();
                  void pending.refetch();
                },
              },
            );
          }}
        >
          <p className="text-sm">
            {key} · {new Date(at).toLocaleString()}
            <br />
            {run_id}
          </p>
          <label>
            {t("workflows.engine.decision")}
            <select
              required
              name="decision"
              defaultValue=""
              className="block w-full rounded-control border border-border bg-surface p-2"
            >
              <option value="" disabled>
                —
              </option>
              <option value="confirmed">{t("workflows.engine.confirmed")}</option>
              <option value="retry_allowed">{t("workflows.engine.retryAllowed")}</option>
            </select>
          </label>
          <Field label={t("workflows.engine.reason")}>
            <FieldControl required name="reason" />
          </Field>
        </FormDialog>
      ))}
    </>
  );
}

export function ErrorTriggerSetting({ settings, onChange, issueOf }: SettingsProps) {
  const { t } = useTranslation();
  const workflows = useQuery(listWorkflowsOptions());
  return (
    <>
      <ChoiceSetting
        label={t("workflows.engine.errorSource")}
        issue={issueOf("error_workflow_id")}
        value={String(settings.error_workflow_id ?? "")}
        options={[
          { label: t("workflows.engine.disabled"), value: "" },
          ...(workflows.data ?? []).map(({ id, name }) => ({ value: id, label: name })),
        ]}
        onChange={(id) =>
          onChange(
            id
              ? { ...settings, error_workflow_id: id, schedule: undefined, webhook: false }
              : { ...settings, error_workflow_id: undefined },
          )
        }
      />
      <p className="text-xs text-muted">{t("workflows.engine.errorHint")}</p>
    </>
  );
}
