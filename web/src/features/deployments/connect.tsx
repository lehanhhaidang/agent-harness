"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type DeploymentResponse, type VerifyTokenResponse, useApiErrorText } from "@/shared/api";
import { Button, FormError, Panel, Tabs, TextareaField } from "@/shared/ui";

import { buildAiPrompt } from "./ai-prompt";
import { CodeBlock } from "./code-block";
import { useAppRoles, useVerifyToken } from "./deployment-queries";
import { apiCurl, apiNode, apiPython, tokenNode, tokenPython, widgetHtml } from "./snippets";

type Props = { appId: string; deployment: DeploymentResponse };

function useOrigin(): string {
  return typeof window === "undefined" ? "" : window.location.origin;
}

/** The standalone page's address (spec P2-08 example 8). */
export function StandaloneLink({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const url = `${useOrigin()}/s/${deployment.code}`;
  return (
    <Panel layout="split" title={t("deployments.sections.connect")}>
      <CodeBlock title={t("deployments.pageUrl")} code={url} />
      <a
        href={url}
        target="_blank"
        rel="noreferrer"
        className="text-sm font-medium text-primary hover:underline"
      >
        {t("deployments.open")}
      </a>
    </Panel>
  );
}

/** What to paste to start: the widget's HTML, or the API calls in each language (spec P2-08 example 10). */
export function QuickStart({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const origin = useOrigin();
  return (
    <Panel
      layout="split"
      title={t("deployments.snippets")}
      description={t("deployments.snippetsHint")}
    >
      {deployment.kind === "widget" ? (
        <CodeBlock
          title={t("deployments.snippetHtml")}
          code={widgetHtml({
            origin,
            code: deployment.code,
            siteKey: deployment.site_key,
            anonymous: deployment.anonymous_enabled,
            hostSignIn: deployment.signing_keys.length > 0 || Boolean(deployment.jwks_url),
          })}
        />
      ) : (
        <SnippetTabs
          label={t("deployments.snippets")}
          snippets={[
            { value: "curl", label: "curl", code: apiCurl(origin, false) },
            {
              value: "curl-stream",
              label: t("deployments.snippetCurlStreaming"),
              code: apiCurl(origin, true),
            },
            { value: "node", label: "Node.js", code: apiNode(origin) },
            { value: "python", label: "Python", code: apiPython(origin) },
          ]}
        />
      )}
    </Panel>
  );
}

/** How the host backend signs a user token; needed only with host sign-in. */
export function TokenSnippets({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const token = {
    kid: deployment.signing_keys[0]?.kid ?? "<kid>",
    rolesClaim: deployment.roles_claim,
    issuer: deployment.jwt_issuer,
    audience: deployment.jwt_audience,
  };
  return (
    <Panel title={t("deployments.tokenSnippets")} description={t("deployments.tokenSnippetsHint")}>
      <SnippetTabs
        label={t("deployments.tokenSnippets")}
        snippets={[
          { value: "node", label: "Node.js", code: tokenNode(token) },
          { value: "python", label: "Python", code: tokenPython(token) },
        ]}
      />
    </Panel>
  );
}

type Snippet = { value: string; label: string; code: string };

function SnippetTabs({ label, snippets }: { label: string; snippets: readonly Snippet[] }) {
  const [tab, setTab] = useState(snippets[0]?.value ?? "");
  return (
    <Tabs
      label={label}
      value={tab}
      onValueChange={setTab}
      items={snippets.map((snippet) => ({
        value: snippet.value,
        label: snippet.label,
        content: <CodeBlock title={snippet.label} code={snippet.code} />,
      }))}
    />
  );
}

/** Copies a prompt that teaches a coding assistant how to connect this deployment (spec P2-08 example 11). */
export function CopyPromptPanel({ appId, deployment }: Props) {
  const { t, i18n } = useTranslation();
  const origin = useOrigin();
  const roles = useAppRoles(appId);
  const [copied, setCopied] = useState(false);
  const prompt = buildAiPrompt(i18n.language, {
    kind: deployment.kind === "api" ? "api" : "widget",
    origin,
    code: deployment.code,
    kids: deployment.signing_keys.map((key) => key.kid),
    rolesClaim: deployment.roles_claim,
    roleMode: deployment.role_match_mode,
    roles: roles.data?.map((role) => role.name) ?? [],
    issuer: deployment.jwt_issuer,
    audience: deployment.jwt_audience,
  });
  return (
    <Panel title={t("deployments.aiPrompt")} description={t("deployments.aiPromptHint")}>
      <div>
        <Button
          onClick={() =>
            void navigator.clipboard.writeText(prompt).then(() => {
              setCopied(true);
              setTimeout(() => setCopied(false), 1500);
            })
          }
        >
          {copied ? t("deployments.copied") : t("deployments.copyPrompt")}
        </Button>
      </div>
    </Panel>
  );
}

/** Checks a pasted token against this deployment's settings. */
export function TokenInspector({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const verify = useVerifyToken();
  const [token, setToken] = useState("");
  return (
    <Panel title={t("deployments.inspector")} description={t("deployments.inspectorHint")}>
      <TextareaField
        name="token"
        label={t("deployments.token")}
        value={token}
        onChange={(event) => setToken(event.currentTarget.value)}
        placeholder="eyJhbGciOiJFUzI1NiIsImtpZCI6…"
      />
      <div>
        <Button
          disabled={!token.trim() || verify.isPending}
          onClick={() =>
            verify.mutate({ path: { deployment_id: deployment.id }, body: { token: token.trim() } })
          }
        >
          {t("deployments.check")}
        </Button>
      </div>
      <FormError>{verify.isError ? errorText(verify.error) : null}</FormError>
      {verify.data ? <InspectionReport report={verify.data} /> : null}
    </Panel>
  );
}

function InspectionReport({ report }: { report: VerifyTokenResponse }) {
  const { t, i18n } = useTranslation();
  const reasonKey = `deployments.reasons.${report.failure_reason}`;
  const yesNo = (value: boolean | null) =>
    value === null ? "—" : value ? t("deployments.yes") : t("deployments.no");
  return (
    <div className="flex flex-col gap-3 text-sm" role="status">
      <p className={report.valid ? "font-semibold text-success" : "font-semibold text-danger"}>
        {report.valid
          ? t("deployments.tokenValid")
          : i18n.exists(reasonKey)
            ? t(reasonKey as "deployments.tokenValid")
            : report.failure_reason}
      </p>
      <dl className="grid gap-2 sm:grid-cols-[12rem_minmax(0,1fr)] [&_dd]:break-all">
        <dt className="text-muted">{t("deployments.header")}</dt>
        <dd className="font-mono">
          {report.header
            ? `alg=${report.header.alg ?? "—"} · kid=${report.header.kid ?? "—"}`
            : "—"}
        </dd>
        <dt className="text-muted">{t("deployments.keySource")}</dt>
        <dd>{report.key_source ?? "—"}</dd>
        <dt className="text-muted">{t("deployments.subject")}</dt>
        <dd className="font-mono">{report.subject ?? "—"}</dd>
        <dt className="text-muted">{t("deployments.expiresIn")}</dt>
        <dd>
          {report.expires_in_seconds === null
            ? "—"
            : t("deployments.seconds", { count: report.expires_in_seconds })}
        </dd>
        <dt className="text-muted">{t("deployments.issuerOk")}</dt>
        <dd>{yesNo(report.issuer_ok)}</dd>
        <dt className="text-muted">{t("deployments.audienceOk")}</dt>
        <dd>{yesNo(report.audience_ok)}</dd>
        <dt className="text-muted">{t("deployments.rawRoles")}</dt>
        <dd className="font-mono">{report.raw_roles.join(", ") || "—"}</dd>
        <dt className="text-muted">{t("deployments.matchedRoles")}</dt>
        <dd>
          {report.matched_roles.length === 0
            ? "—"
            : report.matched_roles
                .map((role) =>
                  role.prompt_published
                    ? role.name
                    : t("deployments.roleUnpublished", { name: role.name }),
                )
                .join(", ")}
        </dd>
        <dt className="text-muted">{t("deployments.unmatchedRoles")}</dt>
        <dd className="font-mono">{report.unmatched_roles.join(", ") || "—"}</dd>
      </dl>
    </div>
  );
}
