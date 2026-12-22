"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, COPIED_RESET_MS } from "@/shared/ui";

/** A snippet with a Copy button. */
export function CodeBlock({ title, code }: { title: string; code: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  return (
    <figure className="flex flex-col gap-1.5">
      <figcaption className="flex items-center justify-between gap-2 text-sm font-medium">
        {title}
        <Button
          variant="secondary"
          onClick={() =>
            void navigator.clipboard.writeText(code).then(() => {
              setCopied(true);
              setTimeout(() => setCopied(false), COPIED_RESET_MS);
            })
          }
        >
          {copied ? t("deployments.copied") : t("deployments.copy")}
        </Button>
      </figcaption>
      <pre className="max-w-full overflow-x-scroll rounded-control border border-border bg-background p-3 font-mono text-xs leading-relaxed">
        {code}
      </pre>
    </figure>
  );
}
