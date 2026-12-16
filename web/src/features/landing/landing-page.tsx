"use client";

import {
  ArrowRight,
  BarChart3,
  BookOpen,
  Clock,
  Code2,
  Cpu,
  Database,
  Globe,
  Moon,
  Server,
  ShieldCheck,
  Sun,
} from "lucide-react";
import Link from "next/link";
import { useTranslation } from "react-i18next";

import { fallbackLanguage, supportedLanguages, useLanguagePreference } from "@/shared/i18n";
import { useIsHydrated, useThemePreference } from "@/shared/theme";
import { cx, Tooltip, TooltipProvider } from "@/shared/ui";

import { LandingDemo } from "./landing-demo";
import { LandingQuickstart } from "./landing-quickstart";

const STACK_BADGES = [
  "OpenAI",
  "Anthropic",
  "Gemini",
  "Ollama",
  "Docling",
  "pgvector",
  "MCP (HTTP)",
  "OpenAPI",
  "Code Sandbox",
] as const;

const primaryLinkClass = cx(
  "inline-flex h-9 shrink-0 items-center justify-center gap-2 rounded-control px-4 text-sm font-medium whitespace-nowrap select-none",
  "border border-primary/80 bg-gradient-to-b from-primary/95 to-primary text-primary-foreground",
  "shadow-[inset_0_1px_0_rgb(255_255_255/0.22),0_1px_2px_rgb(0_0_0/0.2)]",
  "transition-[transform,filter,box-shadow] duration-150 hover:brightness-110 active:scale-[0.975] motion-reduce:transition-none",
);

const secondaryLinkClass = cx(
  "inline-flex h-9 shrink-0 items-center justify-center gap-2 rounded-control px-4 text-sm font-medium whitespace-nowrap select-none",
  "border border-border bg-surface text-foreground",
  "shadow-[inset_0_1px_0_rgb(255_255_255/0.07),0_1px_2px_rgb(0_0_0/0.08)]",
  "transition-[transform,border-color,background-color] duration-150 hover:border-muted/55 hover:bg-foreground/4 active:scale-[0.975] motion-reduce:transition-none",
);

/** Public end-to-end landing page for Agent Harness at `/`. */
export function LandingPage() {
  return (
    <div className="min-h-screen bg-background text-foreground">
      <LandingNavbar />
      <main>
        <LandingHero />
        <LandingCapabilities />
        <LandingArchitecture />
        <LandingQuickstart />
        <LandingChannels />
        <LandingCta />
      </main>
      <LandingFooter />
    </div>
  );
}

function LandingNavbar() {
  const { t } = useTranslation();
  const { language, setLanguage } = useLanguagePreference();
  const { resolvedTheme, setPreference } = useThemePreference();
  const hydrated = useIsHydrated();
  const currentLang = hydrated ? language : fallbackLanguage;
  const nextLang =
    supportedLanguages[(supportedLanguages.indexOf(currentLang) + 1) % supportedLanguages.length] ??
    fallbackLanguage;
  const isDark = hydrated ? resolvedTheme === "dark" : true;
  const ThemeIcon = isDark ? Moon : Sun;

  return (
    <TooltipProvider>
      <header className="sticky top-0 z-40 border-b border-border bg-background/80 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-4 px-6">
          <Link href="/" className="flex items-center gap-2.5 font-semibold tracking-tight">
            <span
              aria-hidden="true"
              className="flex size-6 items-center justify-center rounded-md bg-foreground text-xs font-bold text-background"
            >
              H
            </span>
            <span className="text-sm">{t("appName")}</span>
          </Link>

          <nav className="hidden items-center gap-6 text-sm text-muted md:flex">
            <a href="#capabilities" className="transition-colors hover:text-foreground">
              {t("landing.nav.capabilities")}
            </a>
            <a href="#architecture" className="transition-colors hover:text-foreground">
              {t("landing.nav.architecture")}
            </a>
            <a href="#quickstart" className="transition-colors hover:text-foreground">
              {t("landing.nav.quickstart")}
            </a>
            <a href="#channels" className="transition-colors hover:text-foreground">
              {t("landing.nav.channels")}
            </a>
          </nav>

          <div className="flex items-center gap-1.5">
            <Tooltip label={`${t("nav.language")}: ${currentLang.toUpperCase()}`} side="bottom">
              <button
                type="button"
                aria-label={`${t("nav.language")}: ${currentLang.toUpperCase()}`}
                onClick={() => setLanguage(nextLang)}
                className="flex size-8 cursor-pointer items-center justify-center rounded-control font-mono text-xs font-semibold text-muted uppercase transition-colors hover:bg-foreground/6 hover:text-foreground"
              >
                {currentLang}
              </button>
            </Tooltip>
            <Tooltip label={t("theme.darkMode")} side="bottom">
              <button
                type="button"
                aria-label={t("theme.darkMode")}
                aria-pressed={isDark}
                onClick={() => setPreference(isDark ? "light" : "dark")}
                className="flex size-8 cursor-pointer items-center justify-center rounded-control text-muted transition-colors hover:bg-foreground/6 hover:text-foreground"
              >
                <ThemeIcon size={15} aria-hidden="true" />
              </button>
            </Tooltip>
            <Link
              href="/sign-in"
              className="hidden h-8 items-center rounded-control px-3 text-sm font-medium text-muted transition-colors hover:bg-foreground/6 hover:text-foreground sm:inline-flex"
            >
              {t("landing.nav.signIn")}
            </Link>
            <Link href="/agents" className={cx(primaryLinkClass, "h-8 px-3 text-xs")}>
              {t("landing.nav.openConsole")}
            </Link>
          </div>
        </div>
      </header>
    </TooltipProvider>
  );
}

function LandingHero() {
  const { t } = useTranslation();
  return (
    <section
      className="border-b border-border"
      style={{
        backgroundImage:
          "radial-gradient(60% 50% at 50% 0%, color-mix(in oklch, var(--color-primary) 14%, transparent), transparent 72%)",
      }}
    >
      <div className="mx-auto max-w-6xl px-6 pt-16 pb-20 md:pt-24 md:pb-24">
        <div className="mx-auto max-w-3xl text-center">
          <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-border bg-surface/80 px-3 py-1 text-xs font-medium text-muted">
            <span aria-hidden="true" className="size-1.5 rounded-full bg-success" />
            <span>{t("landing.hero.badge")}</span>
          </div>

          <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl md:text-[54px] md:leading-[1.08]">
            {t("landing.hero.title")}
          </h1>

          <p className="mx-auto mt-5 max-w-2xl text-base leading-relaxed text-muted sm:text-lg">
            {t("landing.hero.subtitle")}
          </p>

          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Link href="/agents" className={primaryLinkClass}>
              {t("landing.hero.ctaPrimary")}
              <ArrowRight size={15} aria-hidden="true" />
            </Link>
            <a href="#quickstart" className={secondaryLinkClass}>
              <Code2 size={15} aria-hidden="true" />
              {t("landing.hero.ctaSecondary")}
            </a>
          </div>
        </div>

        <div className="mx-auto mt-14 max-w-5xl">
          <LandingDemo />
        </div>
      </div>
    </section>
  );
}

function LandingCapabilities() {
  const { t } = useTranslation();
  const cards = [
    {
      icon: ShieldCheck,
      tone: "bg-primary/12 text-primary",
      title: t("landing.features.identityTitle"),
      desc: t("landing.features.identityDesc"),
      footer: 'JWKS / ES256 · sub: "usr_9481" · roles: ["staff"]',
    },
    {
      icon: BookOpen,
      tone: "bg-primary/12 text-primary",
      title: t("landing.features.ragTitle"),
      desc: t("landing.features.ragDesc"),
      footer: "hybrid_search(q) WHERE knowledge_base_id IN agent.bases",
    },
    {
      icon: Clock,
      tone: "bg-warning/14 text-warning",
      title: t("landing.features.approvalTitle"),
      desc: t("landing.features.approvalDesc"),
      footer: "issue_refund(amount: 149) · paused · awaiting admin",
    },
    {
      icon: BarChart3,
      tone: "bg-success/14 text-success",
      title: t("landing.features.opsTitle"),
      desc: t("landing.features.opsDesc"),
      footer: "audit.export → CSV · 1,482 msgs · 99.8% ok",
    },
  ];

  return (
    <section id="capabilities" className="mx-auto max-w-6xl px-6 py-20">
      <div className="max-w-2xl">
        <p className="text-xs font-semibold tracking-wider text-primary uppercase">
          {t("landing.features.eyebrow")}
        </p>
        <h2 className="mt-2 text-2xl font-semibold tracking-tight sm:text-3xl">
          {t("landing.features.title")}
        </h2>
        <p className="mt-3 text-sm leading-relaxed text-muted sm:text-base">
          {t("landing.features.subtitle")}
        </p>
      </div>

      <div className="mt-10 grid gap-4 md:grid-cols-2">
        {cards.map((card) => {
          const Icon = card.icon;
          return (
            <article
              key={card.title}
              className="flex flex-col justify-between gap-5 rounded-panel border border-border bg-surface p-6 shadow-xs"
            >
              <div className="space-y-2.5">
                <div
                  className={cx(
                    "flex size-9 items-center justify-center rounded-control border border-border",
                    card.tone,
                  )}
                >
                  <Icon size={18} aria-hidden="true" />
                </div>
                <h3 className="text-base font-semibold">{card.title}</h3>
                <p className="text-sm leading-relaxed text-muted">{card.desc}</p>
              </div>
              <div className="rounded-control border border-border bg-background px-3.5 py-2.5 font-mono text-xs text-muted">
                {card.footer}
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}

function LandingArchitecture() {
  const { t } = useTranslation();
  const layers = [
    { icon: Globe, title: t("landing.arch.edgeTitle"), desc: t("landing.arch.edgeDesc") },
    { icon: Server, title: t("landing.arch.apiTitle"), desc: t("landing.arch.apiDesc") },
    { icon: Cpu, title: t("landing.arch.workerTitle"), desc: t("landing.arch.workerDesc") },
    { icon: Database, title: t("landing.arch.dataTitle"), desc: t("landing.arch.dataDesc") },
  ];

  return (
    <section id="architecture" className="border-t border-border bg-background">
      <div className="mx-auto max-w-6xl px-6 py-20">
        <div className="max-w-2xl">
          <p className="text-xs font-semibold tracking-wider text-primary uppercase">
            {t("landing.arch.eyebrow")}
          </p>
          <h2 className="mt-2 text-2xl font-semibold tracking-tight sm:text-3xl">
            {t("landing.arch.title")}
          </h2>
          <p className="mt-3 text-sm leading-relaxed text-muted sm:text-base">
            {t("landing.arch.subtitle")}
          </p>
        </div>

        <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {layers.map((layer, index) => {
            const Icon = layer.icon;
            return (
              <div
                key={layer.title}
                className="flex flex-col gap-3 rounded-panel border border-border bg-surface p-5"
              >
                <div className="flex items-center justify-between text-xs text-muted">
                  <span className="font-mono">0{index + 1}</span>
                  <Icon size={16} aria-hidden="true" />
                </div>
                <h3 className="text-sm font-semibold">{layer.title}</h3>
                <p className="text-xs leading-relaxed text-muted">{layer.desc}</p>
              </div>
            );
          })}
        </div>

        <div className="mt-6 flex flex-wrap items-center gap-2">
          {STACK_BADGES.map((badge) => (
            <span
              key={badge}
              className="rounded-full border border-border bg-surface px-3 py-1 font-mono text-xs text-muted"
            >
              {badge}
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}

function LandingChannels() {
  const { t } = useTranslation();
  const channels = [
    {
      code: "01 · IFRAME",
      title: t("landing.channels.widgetTitle"),
      desc: t("landing.channels.widgetDesc"),
    },
    {
      code: "02 · /s/:code",
      title: t("landing.channels.standaloneTitle"),
      desc: t("landing.channels.standaloneDesc"),
    },
    {
      code: "03 · CONSOLE",
      title: t("landing.channels.consoleTitle"),
      desc: t("landing.channels.consoleDesc"),
    },
    {
      code: "04 · REST / SSE",
      title: t("landing.channels.apiTitle"),
      desc: t("landing.channels.apiDesc"),
    },
  ];

  return (
    <section id="channels" className="mx-auto max-w-6xl px-6 py-20">
      <div className="max-w-2xl">
        <p className="text-xs font-semibold tracking-wider text-primary uppercase">
          {t("landing.channels.eyebrow")}
        </p>
        <h2 className="mt-2 text-2xl font-semibold tracking-tight sm:text-3xl">
          {t("landing.channels.title")}
        </h2>
      </div>

      <div className="mt-8 grid divide-y divide-border overflow-hidden rounded-panel border border-border bg-surface sm:grid-cols-2 sm:divide-x lg:grid-cols-4 lg:divide-y-0">
        {channels.map((channel) => (
          <div key={channel.code} className="space-y-2 p-5">
            <div className="font-mono text-xs text-muted">{channel.code}</div>
            <h3 className="font-semibold">{channel.title}</h3>
            <p className="text-xs leading-relaxed text-muted">{channel.desc}</p>
          </div>
        ))}
      </div>
    </section>
  );
}

function LandingCta() {
  const { t } = useTranslation();
  return (
    <section className="mx-auto max-w-6xl px-6 pb-20">
      <div
        className="flex flex-col items-start justify-between gap-6 rounded-panel border border-border bg-surface p-8 sm:flex-row sm:items-center md:p-10"
        style={{
          backgroundImage:
            "radial-gradient(80% 120% at 100% 0%, color-mix(in oklch, var(--color-primary) 14%, transparent), transparent 65%)",
        }}
      >
        <div className="space-y-1.5">
          <h2 className="text-xl font-semibold tracking-tight sm:text-2xl">
            {t("landing.cta.title")}
          </h2>
          <p className="text-sm text-muted">{t("landing.cta.subtitle")}</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Link href="/sign-in" className={secondaryLinkClass}>
            {t("landing.nav.signIn")}
          </Link>
          <Link href="/agents" className={primaryLinkClass}>
            {t("landing.nav.openConsole")}
            <ArrowRight size={15} aria-hidden="true" />
          </Link>
        </div>
      </div>
    </section>
  );
}

function LandingFooter() {
  const { t } = useTranslation();
  return (
    <footer className="border-t border-border">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-6 text-xs text-muted">
        <div className="flex items-center gap-2">
          <span
            aria-hidden="true"
            className="flex size-5 items-center justify-center rounded bg-foreground text-[10px] font-bold text-background"
          >
            H
          </span>
          <span>{t("landing.footer.tagline")}</span>
        </div>
        <div className="flex items-center gap-4">
          <a href="#capabilities" className="transition-colors hover:text-foreground">
            {t("landing.nav.capabilities")}
          </a>
          <a href="#architecture" className="transition-colors hover:text-foreground">
            {t("landing.nav.architecture")}
          </a>
          <a href="#quickstart" className="transition-colors hover:text-foreground">
            {t("landing.nav.quickstart")}
          </a>
          <Link href="/agents" className="transition-colors hover:text-foreground">
            {t("landing.nav.openConsole")}
          </Link>
        </div>
      </div>
    </footer>
  );
}
