"use client";

import { ArrowUp, MessageCircle, Sparkles } from "lucide-react";
import { type CSSProperties, type FocusEvent, type FormEvent, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type DeploymentAppearanceSchema,
  type DeploymentResponse,
  useApiErrorText,
} from "@/shared/api";
import { Button, cx, Field, FieldControl, FormError, Panel, useSaveIndicator } from "@/shared/ui";

import { useUpdateDeployment } from "./deployment-queries";

const ACCENT_PRESETS = ["#4f6ef7", "#10b981", "#f43f5e", "#f59e0b", "#8b5cf6", "#18181b"] as const;

const THEMES = ["auto", "dark", "light"] as const;
const LAUNCHERS = ["pill", "circle"] as const;
const POSITIONS = ["right", "left"] as const;
const RADII = ["sm", "md", "lg"] as const;

const RADIUS_PX: Record<(typeof RADII)[number], string> = {
  sm: "10px",
  md: "16px",
  lg: "22px",
};

const DEFAULT_APPEARANCE: Required<DeploymentAppearanceSchema> = {
  theme: "auto",
  accent_color: null,
  title: null,
  subtitle: null,
  welcome_message: null,
  starter_prompts: [],
  launcher_style: "pill",
  launcher_label: null,
  position: "right",
  radius: "md",
};

function toDraft(
  raw: DeploymentAppearanceSchema | undefined,
): Required<DeploymentAppearanceSchema> {
  return {
    theme: raw?.theme ?? "auto",
    accent_color: raw?.accent_color ?? null,
    title: raw?.title ?? null,
    subtitle: raw?.subtitle ?? null,
    welcome_message: raw?.welcome_message ?? null,
    starter_prompts: raw?.starter_prompts ?? [],
    launcher_style: raw?.launcher_style ?? "pill",
    launcher_label: raw?.launcher_label ?? null,
    position: raw?.position ?? "right",
    radius: raw?.radius ?? "md",
  };
}

function normalizeDraft(
  draft: Required<DeploymentAppearanceSchema>,
): Required<DeploymentAppearanceSchema> {
  const trim = (value: string | null) => {
    const cleaned = value?.trim();
    return cleaned ? cleaned : null;
  };
  return {
    ...draft,
    accent_color: trim(draft.accent_color)?.toLowerCase() ?? null,
    title: trim(draft.title),
    subtitle: trim(draft.subtitle),
    welcome_message: trim(draft.welcome_message),
    starter_prompts: draft.starter_prompts
      .map((line) => line.trim())
      .filter(Boolean)
      .slice(0, 4),
    launcher_label: trim(draft.launcher_label),
  };
}

function sameAppearance(
  a: Required<DeploymentAppearanceSchema>,
  b: Required<DeploymentAppearanceSchema>,
): boolean {
  return (
    a.theme === b.theme &&
    a.accent_color === b.accent_color &&
    a.title === b.title &&
    a.subtitle === b.subtitle &&
    a.welcome_message === b.welcome_message &&
    a.launcher_style === b.launcher_style &&
    a.launcher_label === b.launcher_label &&
    a.position === b.position &&
    a.radius === b.radius &&
    a.starter_prompts.length === b.starter_prompts.length &&
    a.starter_prompts.every((item, idx) => item === b.starter_prompts[idx])
  );
}

/** Visual customizer with live preview; saves once via Save button or when focus leaves the form. */
export function AppearanceSettings({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
  const indicator = useSaveIndicator();
  const formRef = useRef<HTMLFormElement>(null);
  const isWidget = deployment.kind === "widget";

  const saved = normalizeDraft(toDraft(deployment.appearance));
  const [draft, setDraft] = useState<Required<DeploymentAppearanceSchema>>(() => saved);
  const [startersText, setStartersText] = useState(() => saved.starter_prompts.join("\n"));

  const normalized = normalizeDraft(draft);
  const dirty = !sameAppearance(normalized, saved);

  function save(next: Required<DeploymentAppearanceSchema>) {
    const payload = normalizeDraft(next);
    if (sameAppearance(payload, saved) || update.isPending) return;
    indicator.markSaving();
    update.mutate(
      { path: { deployment_id: deployment.id }, body: { appearance: payload } },
      { onSuccess: indicator.markSaved, onError: indicator.markIdle },
    );
  }

  function updateField<K extends keyof Required<DeploymentAppearanceSchema>>(
    key: K,
    value: Required<DeploymentAppearanceSchema>[K],
  ) {
    setDraft((prev) => ({ ...prev, [key]: value }));
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    save(draft);
  }

  function handleFormBlur(event: FocusEvent<HTMLFormElement>) {
    const nextFocus = event.relatedTarget as Node | null;
    if (nextFocus && formRef.current?.contains(nextFocus)) return;
    if (dirty) save(draft);
  }

  function resetDefaults() {
    setDraft(DEFAULT_APPEARANCE);
    setStartersText("");
    save(DEFAULT_APPEARANCE);
  }

  return (
    <Panel
      title={t("deployments.sections.appearance")}
      description={t("deployments.sections.appearanceHint")}
      saveState={indicator.status}
      savingLabel={t("common.saving")}
      savedLabel={t("common.saved")}
      actions={
        <Button variant="ghost" className="h-8 px-2.5 text-xs" onClick={resetDefaults}>
          {t("deployments.appearance.reset")}
        </Button>
      }
    >
      <form
        ref={formRef}
        onSubmit={handleSubmit}
        onBlur={handleFormBlur}
        className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]"
      >
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-6">
            <SegmentGroup
              label={t("deployments.appearance.theme")}
              value={draft.theme}
              options={THEMES.map((v) => ({
                value: v,
                label: t(`deployments.appearance.themes.${v}`),
              }))}
              onChange={(v) => updateField("theme", v)}
            />
            {isWidget ? (
              <SegmentGroup
                label={t("deployments.appearance.radius")}
                value={draft.radius}
                options={RADII.map((v) => ({
                  value: v,
                  label: t(`deployments.appearance.radii.${v}`),
                }))}
                onChange={(v) => updateField("radius", v)}
              />
            ) : null}
          </div>

          <div className="flex flex-col gap-2">
            <span className="text-sm font-medium">{t("deployments.appearance.accentColor")}</span>
            <div className="flex flex-wrap items-center gap-2">
              {ACCENT_PRESETS.map((hex) => {
                const selected = draft.accent_color === hex;
                return (
                  <button
                    key={hex}
                    type="button"
                    aria-label={hex}
                    aria-pressed={selected}
                    onClick={() => updateField("accent_color", hex)}
                    className={cx(
                      "size-7 cursor-pointer rounded-full border border-foreground/15 transition-transform active:scale-90",
                      selected && "ring-2 ring-foreground ring-offset-2 ring-offset-surface",
                    )}
                    style={{ backgroundColor: hex }}
                  />
                );
              })}
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-control border border-border bg-background/60 px-2 py-1 text-xs text-muted">
                <input
                  type="color"
                  aria-label={t("deployments.appearance.accentColor")}
                  value={draft.accent_color ?? ACCENT_PRESETS[0]}
                  onChange={(event) => updateField("accent_color", event.currentTarget.value)}
                  className="size-4 cursor-pointer border-0 bg-transparent p-0"
                />
                <span className="font-mono">{draft.accent_color ?? "default"}</span>
              </label>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={t("deployments.appearance.title")}>
              <FieldControl
                maxLength={80}
                value={draft.title ?? ""}
                placeholder={t("deployments.appearance.titlePlaceholder")}
                onChange={(e) => updateField("title", e.currentTarget.value || null)}
              />
            </Field>
            <Field label={t("deployments.appearance.subtitle")}>
              <FieldControl
                maxLength={140}
                value={draft.subtitle ?? ""}
                placeholder={t("deployments.appearance.subtitlePlaceholder")}
                onChange={(e) => updateField("subtitle", e.currentTarget.value || null)}
              />
            </Field>
          </div>

          <div className="flex flex-col gap-1.5">
            <label htmlFor={`welcome-${deployment.id}`} className="text-sm font-medium">
              {t("deployments.appearance.welcome")}
            </label>
            <textarea
              id={`welcome-${deployment.id}`}
              rows={2}
              maxLength={400}
              value={draft.welcome_message ?? ""}
              placeholder={t("deployments.appearance.welcomePlaceholder")}
              onChange={(e) => updateField("welcome_message", e.currentTarget.value || null)}
              className="w-full rounded-control border border-border bg-background/50 px-3 py-2 text-sm shadow-[inset_0_1px_2px_rgb(0_0_0/0.1)] placeholder:text-muted focus:border-primary focus:bg-surface focus:outline-none"
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <label htmlFor={`starters-${deployment.id}`} className="text-sm font-medium">
              {t("deployments.appearance.starters")}
            </label>
            <textarea
              id={`starters-${deployment.id}`}
              rows={3}
              value={startersText}
              onChange={(e) => {
                setStartersText(e.currentTarget.value);
                updateField(
                  "starter_prompts",
                  e.currentTarget.value
                    .split("\n")
                    .map((line) => line.trim())
                    .filter(Boolean)
                    .slice(0, 4),
                );
              }}
              className="w-full rounded-control border border-border bg-background/50 px-3 py-2 text-sm shadow-[inset_0_1px_2px_rgb(0_0_0/0.1)] placeholder:text-muted focus:border-primary focus:bg-surface focus:outline-none"
            />
            <span className="text-xs text-muted">{t("deployments.appearance.startersHint")}</span>
          </div>

          {isWidget ? (
            <div className="grid gap-4 border-t border-border pt-4 sm:grid-cols-3">
              <SegmentGroup
                label={t("deployments.appearance.launcherStyle")}
                value={draft.launcher_style}
                options={LAUNCHERS.map((v) => ({
                  value: v,
                  label: t(`deployments.appearance.launcherStyles.${v}`),
                }))}
                onChange={(v) => updateField("launcher_style", v)}
              />
              <SegmentGroup
                label={t("deployments.appearance.position")}
                value={draft.position}
                options={POSITIONS.map((v) => ({
                  value: v,
                  label: t(`deployments.appearance.positions.${v}`),
                }))}
                onChange={(v) => updateField("position", v)}
              />
              <Field label={t("deployments.appearance.launcherLabel")}>
                <FieldControl
                  maxLength={32}
                  value={draft.launcher_label ?? ""}
                  placeholder={t("deployments.appearance.launcherLabelPlaceholder")}
                  onChange={(e) => updateField("launcher_label", e.currentTarget.value || null)}
                />
              </Field>
            </div>
          ) : null}

          <FormError>{update.isError ? errorText(update.error) : null}</FormError>

          <div className="flex items-center justify-end gap-2 pt-1">
            <Button type="submit" disabled={!dirty || update.isPending}>
              {t("common.save")}
            </Button>
          </div>
        </div>

        <LiveAppearancePreview
          appearance={draft}
          isWidget={isWidget}
          fallbackTitle={deployment.name}
        />
      </form>
    </Panel>
  );
}

function SegmentGroup<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: readonly { value: T; label: string }[];
  onChange: (next: T) => void;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-sm font-medium">{label}</span>
      <div className="inline-flex w-fit rounded-control border border-border bg-background/70 p-0.5">
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={value === option.value}
            onClick={() => onChange(option.value)}
            className={cx(
              "cursor-pointer rounded px-2.5 py-1 text-xs font-medium transition-colors",
              value === option.value
                ? "bg-surface text-foreground shadow-xs"
                : "text-muted hover:text-foreground",
            )}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function LiveAppearancePreview({
  appearance,
  isWidget,
  fallbackTitle,
}: {
  appearance: Required<DeploymentAppearanceSchema>;
  isWidget: boolean;
  fallbackTitle: string;
}) {
  const { t } = useTranslation();
  const accent = appearance.accent_color ?? "var(--color-primary)";
  const title = appearance.title || fallbackTitle;
  const previewTheme = appearance.theme === "auto" ? undefined : appearance.theme;
  const style = { "--color-primary": accent } as CSSProperties;

  return (
    <div className="flex flex-col gap-2.5">
      <span className="text-xs font-medium text-muted">{t("deployments.appearance.preview")}</span>
      <div
        data-theme={previewTheme}
        style={{
          ...style,
          borderRadius: isWidget ? RADIUS_PX[appearance.radius] : "0.5rem",
        }}
        className="flex h-[360px] flex-col overflow-hidden border border-border bg-background text-foreground shadow-md"
      >
        <div className="flex items-center gap-2.5 border-b border-border bg-surface px-3.5 py-2.5">
          <span
            aria-hidden="true"
            className="flex size-7 shrink-0 items-center justify-center rounded-full text-primary-foreground"
            style={{ backgroundColor: accent }}
          >
            <Sparkles size={13} />
          </span>
          <div className="min-w-0">
            <div className="truncate text-xs font-semibold">{title}</div>
            {appearance.subtitle ? (
              <div className="truncate text-[11px] text-muted">{appearance.subtitle}</div>
            ) : null}
          </div>
        </div>

        <div className="flex flex-1 flex-col justify-between gap-3 overflow-hidden p-3.5 text-xs">
          <div className="space-y-1.5 pt-2 text-center">
            <div className="font-semibold">{title}</div>
            <p className="line-clamp-3 text-[11px] text-muted">
              {appearance.welcome_message || t("widget.empty")}
            </p>
          </div>
          {appearance.starter_prompts.length > 0 ? (
            <div className="space-y-1">
              {appearance.starter_prompts.slice(0, 2).map((prompt) => (
                <div
                  key={prompt}
                  className="truncate rounded-control border border-border bg-surface px-2.5 py-1.5 text-[11px] text-foreground"
                >
                  {prompt}
                </div>
              ))}
            </div>
          ) : null}
        </div>

        <div className="p-2.5 pt-0">
          <div className="flex items-center justify-between rounded-panel border border-border bg-surface px-2.5 py-1.5 text-[11px] text-muted">
            <span>{t("widget.placeholder")}</span>
            <span
              aria-hidden="true"
              className="flex size-6 items-center justify-center rounded-control text-primary-foreground"
              style={{ backgroundColor: accent }}
            >
              <ArrowUp size={12} />
            </span>
          </div>
        </div>
      </div>

      {isWidget ? (
        <div
          className={cx("flex", appearance.position === "left" ? "justify-start" : "justify-end")}
        >
          <span
            className={cx(
              "inline-flex h-10 items-center justify-center gap-1.5 rounded-full text-xs font-medium text-primary-foreground shadow-md",
              appearance.launcher_style === "circle" ? "w-10" : "px-4",
            )}
            style={{ backgroundColor: accent }}
          >
            <MessageCircle size={15} aria-hidden="true" />
            {appearance.launcher_style === "pill" ? (
              <span>{appearance.launcher_label || t("widget.title")}</span>
            ) : null}
          </span>
        </div>
      ) : null}
    </div>
  );
}
