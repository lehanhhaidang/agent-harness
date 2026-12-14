"use client";

import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, cx } from "@/shared/ui";

type SnippetKey = "compose" | "embed" | "jwt";

const SNIPPETS: Record<SnippetKey, { label: string; code: string }> = {
  compose: {
    label: "docker-compose.yml",
    code: `services:
  agent-harness:
    image: ghcr.io/your-org/agent-harness:latest
    ports:
      - "3000:3000"
    environment:
      MASTER_KEY: \${HARNESS_MASTER_KEY}
      DATABASE_URL: postgresql://harness:secret@postgres:5432/harness
      REDIS_URL: redis://redis:6379/0`,
  },
  embed: {
    label: "embed.html",
    code: `<!-- Paste before </body> on any allowed origin -->
<script
  src="https://chat.yourdomain.com/embed.js"
  data-app-code="app_9f8e2c"
  data-site-key="pk_live_48a1"
  defer
></script>`,
  },
  jwt: {
    label: "session.ts",
    code: `// Exchange your signed-in user for a short-lived Harness session
window.HarnessChat.init({
  appCode: "app_9f8e2c",
  getSession: async () => {
    const res = await fetch("/api/harness-token", { method: "POST" });
    return res.json(); // { token, expiresIn }
  },
});`,
  },
};

const KEYS: readonly SnippetKey[] = ["compose", "embed", "jwt"];
const COPIED_RESET_MS = 1400;

/** 3-step integration guide paired with copyable Docker, embed, and JWT snippets. */
export function LandingQuickstart() {
  const { t } = useTranslation();
  const [active, setActive] = useState<SnippetKey>("compose");
  const [copied, setCopied] = useState(false);

  function copy() {
    void navigator.clipboard?.writeText(SNIPPETS[active].code);
    setCopied(true);
    window.setTimeout(() => setCopied(false), COPIED_RESET_MS);
  }

  const steps = [
    { title: t("landing.quickstart.step1Title"), desc: t("landing.quickstart.step1Desc") },
    { title: t("landing.quickstart.step2Title"), desc: t("landing.quickstart.step2Desc") },
    { title: t("landing.quickstart.step3Title"), desc: t("landing.quickstart.step3Desc") },
  ];

  return (
    <section id="quickstart" className="border-y border-border bg-surface/45">
      <div className="mx-auto grid max-w-6xl items-start gap-10 px-6 py-20 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <div className="space-y-4">
          <p className="text-xs font-semibold tracking-wider text-primary uppercase">
            {t("landing.quickstart.eyebrow")}
          </p>
          <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            {t("landing.quickstart.title")}
          </h2>
          <p className="text-sm leading-relaxed text-muted sm:text-base">
            {t("landing.quickstart.subtitle")}
          </p>
          <ol className="space-y-3 pt-2 text-sm">
            {steps.map((step, index) => (
              <li key={step.title} className="flex items-start gap-3">
                <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full border border-border bg-surface text-xs font-semibold">
                  {index + 1}
                </span>
                <span className="text-muted">
                  <strong className="font-medium text-foreground">{step.title}</strong>
                  {" — "}
                  {step.desc}
                </span>
              </li>
            ))}
          </ol>
        </div>

        <div className="overflow-hidden rounded-panel border border-border bg-surface shadow-sm">
          <div className="flex items-center justify-between gap-2 border-b border-border bg-background/55 px-3 py-2">
            <div role="tablist" aria-label="Quickstart code" className="flex items-center gap-1">
              {KEYS.map((key) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={active === key}
                  onClick={() => setActive(key)}
                  className={cx(
                    "cursor-pointer rounded-control px-2.5 py-1 font-mono text-xs font-medium transition-colors",
                    active === key
                      ? "bg-foreground/9 text-foreground"
                      : "text-muted hover:text-foreground",
                  )}
                >
                  {SNIPPETS[key].label}
                </button>
              ))}
            </div>
            <Button variant="ghost" className="h-7 px-2.5 text-xs" onClick={copy}>
              {copied ? (
                <Check size={13} aria-hidden="true" />
              ) : (
                <Copy size={13} aria-hidden="true" />
              )}
              {copied ? t("landing.quickstart.copied") : t("landing.quickstart.copy")}
            </Button>
          </div>
          <pre className="overflow-x-auto bg-background p-5 font-mono text-xs leading-6 text-foreground">
            {SNIPPETS[active].code}
          </pre>
        </div>
      </div>
    </section>
  );
}
