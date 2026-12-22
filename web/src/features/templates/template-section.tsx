"use client";

import { ArrowRight } from "lucide-react";
import { useTranslation } from "react-i18next";

import {
  Badge,
  Button,
  CardGrid,
  DialogClose,
  DialogContent,
  DialogRoot,
  DialogTrigger,
  GRID_CARD_CLASS,
} from "@/shared/ui";

import { type Template, type TemplateKind, templatesOf } from "./templates";
import { workflowTemplate } from "./workflow-packages";
import { ImportWorkflowButton } from "@/features/workflow-packages";

/** "Start from a template", below the workspace's own agents or workflows. */
export function TemplateSection({ kind }: { kind: TemplateKind }) {
  const { t } = useTranslation();
  return (
    <section className="mt-10 flex flex-col gap-3" aria-labelledby={`templates-${kind}`}>
      <div className="flex flex-col gap-1">
        <h2 id={`templates-${kind}`} className="text-base font-semibold">
          {t("templates.title")}
        </h2>
        <p className="text-sm text-muted">{t(`templates.description.${kind}`)}</p>
      </div>
      <TemplateGrid kind={kind} />
    </section>
  );
}

/** The same templates behind a button, for a page whose list comes first. */
export function TemplateDialog({ kind }: { kind: TemplateKind }) {
  const { t } = useTranslation();
  return (
    <DialogRoot>
      <DialogTrigger render={<Button variant="secondary" />}>{t("templates.title")}</DialogTrigger>
      <DialogContent
        title={t("templates.title")}
        description={t(`templates.description.${kind}`)}
        className="sm:max-w-4xl!"
      >
        <TemplateGrid kind={kind} />
      </DialogContent>
    </DialogRoot>
  );
}

function TemplateGrid({ kind }: { kind: TemplateKind }) {
  return (
    <CardGrid>
      {templatesOf(kind).map((template) => (
        <TemplateCard key={template.id} template={template} />
      ))}
    </CardGrid>
  );
}

function TemplateCard({ template }: { template: Template }) {
  const { t } = useTranslation();
  const Icon = template.icon;
  const base = `templates.items.${template.id}` as const;
  return (
    <DialogRoot>
      <DialogTrigger className={GRID_CARD_CLASS}>
        <div className="flex items-start justify-between gap-3">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-control bg-primary/10 text-primary">
            <Icon size={18} aria-hidden="true" />
          </span>
          <Badge>{t("templates.badge")}</Badge>
        </div>
        <div className="flex flex-col gap-1">
          <span className="text-sm font-medium text-foreground">{t(`${base}.title`)}</span>
          <span className="line-clamp-2 text-xs text-muted">{t(`${base}.description`)}</span>
        </div>
        <span className="mt-auto flex items-center gap-1 text-xs font-medium text-primary">
          {t("templates.preview")}
          <ArrowRight
            size={13}
            aria-hidden="true"
            className="transition-transform duration-150 group-hover:translate-x-0.5 motion-reduce:transition-none"
          />
        </span>
      </DialogTrigger>
      <TemplatePreview template={template} />
    </DialogRoot>
  );
}

function TemplatePreview({ template }: { template: Template }) {
  const { t } = useTranslation();
  const base = `templates.items.${template.id}` as const;
  const bundle = workflowTemplate(template.id, t(`${base}.title`));
  const list = (part: "steps" | "needs"): string[] => t(`${base}.${part}`, { returnObjects: true });
  return (
    <DialogContent
      title={t(`${base}.title`)}
      description={t(`${base}.description`)}
      className="sm:max-w-lg!"
    >
      <div className="flex flex-col gap-5 text-sm">
        <div className="flex flex-col gap-2">
          <h3 className="font-medium">{t(`templates.stepsTitle.${template.kind}`)}</h3>
          <ol className="flex flex-col gap-1.5">
            {list("steps").map((step, index) => (
              <li key={step} className="flex gap-2.5">
                <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-foreground/6 text-xs text-muted tabular-nums">
                  {index + 1}
                </span>
                <span>{step}</span>
              </li>
            ))}
          </ol>
        </div>
        <div className="flex flex-col gap-2">
          <h3 className="font-medium">{t("templates.needsTitle")}</h3>
          <ul className="flex list-disc flex-col gap-1 pl-5 text-muted">
            {list("needs").map((need) => (
              <li key={need}>{need}</li>
            ))}
          </ul>
        </div>
        <div className="flex items-center justify-end gap-3 border-t border-border pt-4">
          {!bundle ? <span className="text-xs text-muted">{t("templates.soon")}</span> : null}
          <DialogClose render={<Button variant="secondary" />}>{t("templates.close")}</DialogClose>
          {bundle ? (
            <ImportWorkflowButton template={bundle} />
          ) : (
            <Button disabled>{t("templates.use")}</Button>
          )}
        </div>
      </div>
    </DialogContent>
  );
}
