"use client";

import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { CheckboxField, FormError, Panel, Tabs } from "@/shared/ui";

import { CodeBlock } from "./code-block";
import {
  useCallableWorkflows,
  useSetCallableWorkflows,
  useWorkflowTools,
} from "./deployment-queries";
import { mcpConfig, workflowCurl } from "./snippets";

/** Which workflows the keys of an `api` deployment may call, over HTTP and MCP (spec W10-09). */
export function CallableWorkflows({ deploymentId }: { deploymentId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const tools = useWorkflowTools();
  const listed = useCallableWorkflows(deploymentId);
  const save = useSetCallableWorkflows(deploymentId);
  const chosen = listed.data?.workflow_tool_ids ?? [];
  const example = tools.data?.find((tool) => chosen.includes(tool.id));
  const failed = [save, tools, listed].find((request) => request.isError);
  const choose = (id: string, on: boolean) =>
    save.mutate({
      path: { deployment_id: deploymentId },
      body: { workflow_tool_ids: on ? [...chosen, id] : chosen.filter((other) => other !== id) },
    });
  return (
    <Panel
      layout="split"
      title={t("deployments.workflows.title")}
      description={t("deployments.workflows.hint")}
    >
      {tools.data?.length === 0 ? (
        <p className="text-sm text-muted">
          {t("deployments.workflows.none")}{" "}
          <Link href="/tools/workflows" className="font-medium text-primary hover:underline">
            {t("deployments.workflows.offer")}
          </Link>
        </p>
      ) : null}
      {listed.data ? (
        <ul className="flex flex-col gap-2">
          {tools.data?.map((tool) => (
            <li key={tool.id}>
              <CheckboxField
                label={
                  tool.ready ? tool.name : t("deployments.workflows.notReady", { name: tool.name })
                }
                checked={chosen.includes(tool.id)}
                disabled={save.isPending}
                onCheckedChange={(on) => choose(tool.id, on)}
              />
            </li>
          ))}
        </ul>
      ) : null}
      <FormError>{failed ? errorText(failed.error) : null}</FormError>
      {example ? <Examples name={example.tool_name} /> : null}
    </Panel>
  );
}

function Examples({ name }: { name: string }) {
  const { t } = useTranslation();
  const [tab, setTab] = useState("curl");
  const { origin } = window.location;
  return (
    <Tabs
      label={t("deployments.workflows.examples")}
      value={tab}
      onValueChange={setTab}
      items={[
        {
          value: "curl",
          label: "curl",
          content: <CodeBlock title="curl" code={workflowCurl(origin, name)} />,
        },
        { value: "mcp", label: "MCP", content: <CodeBlock title="MCP" code={mcpConfig(origin)} /> },
      ]}
    />
  );
}
