"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Sparkles, SquarePen } from "lucide-react";
import { useRouter } from "next/navigation";
import { type CSSProperties, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  ChatComposer,
  ConversationList,
  conversationListKey,
  fetchConversationMessages,
  MessageList,
  useChatStream,
  useDeleteWidgetConversation,
  useWidgetConversations,
} from "@/features/chat-widget";
import { SignOutButton } from "@/features/session";
import { apiErrorCode, INVALID_SESSION, type StandaloneSettingsResponse } from "@/shared/api";
import { fallbackLanguage, supportedLanguages, useLanguagePreference } from "@/shared/i18n";
import { useIsHydrated, useThemePreference } from "@/shared/theme";
import { Button, cx, Skeleton, Switch } from "@/shared/ui";

import {
  type StandaloneSession,
  useStandaloneSession,
  useStandaloneSettings,
} from "./use-standalone-session";

export function StandaloneChatPage({ code }: { code: string }) {
  const router = useRouter();
  const settings = useStandaloneSettings(code);
  const session = useStandaloneSession(code, settings.data);
  const sessionError = session.isError ? apiErrorCode(session.error) : null;
  const signInHref = `/sign-in?next=${encodeURIComponent(`/s/${code}`)}`;

  useEffect(() => {
    if (sessionError === INVALID_SESSION) {
      router.replace(signInHref);
    }
  }, [router, sessionError, signInHref]);

  if (settings.isError) return <StandaloneNotice kind="not_found" signInHref={signInHref} />;
  if (sessionError === INVALID_SESSION) return <StandaloneSkeleton />;
  if (session.isError) {
    const unmapped = sessionError === "standalone_role_not_mapped";
    return (
      <StandaloneNotice
        kind={unmapped ? "role_not_mapped" : "unavailable"}
        signInHref={signInHref}
        showSignOut={unmapped}
      />
    );
  }
  if (!settings.data || !session.data) return <StandaloneSkeleton />;

  return (
    <StandaloneWorkspace
      code={code}
      settings={settings.data}
      session={session.data}
      signInHref={signInHref}
      onRenew={async () => (await session.refetch()).data?.token}
    />
  );
}

type WorkspaceProps = {
  code: string;
  settings: StandaloneSettingsResponse;
  session: StandaloneSession;
  signInHref: string;
  onRenew: () => Promise<string | undefined>;
};

function StandaloneWorkspace({ code, settings, session, signInHref, onRenew }: WorkspaceProps) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const scopeKey = `standalone:${code}:${session.email ?? "public"}`;
  const auth = { token: () => session.token, renew: onRenew };
  const refreshList = () => {
    if (settings.history_enabled) {
      void queryClient.invalidateQueries({ queryKey: conversationListKey(scopeKey) });
    }
  };
  const { state, ask, decide, answer, loadConversation, stop, reset } = useChatStream(
    auth,
    refreshList,
  );
  const history = useWidgetConversations(auth, scopeKey, settings.history_enabled);
  const remove = useDeleteWidgetConversation(auth, scopeKey);

  const appearance = settings.appearance;
  const brandTitle = appearance?.title || settings.app_name;
  const brandSubtitle = appearance?.subtitle || null;
  const activeTitle = history.data?.find((c) => c.id === state.conversationId)?.title ?? brandTitle;
  const themeOverride =
    appearance?.theme && appearance.theme !== "auto" ? appearance.theme : undefined;
  const accentStyle = appearance?.accent_color
    ? ({ "--color-primary": appearance.accent_color } as CSSProperties)
    : undefined;

  async function selectConversation(conversationId: string) {
    setSidebarOpen(false);
    try {
      const loaded = await fetchConversationMessages(auth, conversationId);
      loadConversation(conversationId, loaded.messages);
    } catch {
      // Ignore concurrent deletion.
    }
  }

  function deleteConversation(conversationId: string) {
    remove.mutate(conversationId, {
      onSuccess: () => {
        if (state.conversationId === conversationId) reset();
      },
    });
  }

  return (
    <div
      data-theme={themeOverride}
      style={accentStyle}
      className="flex h-dvh overflow-hidden bg-background text-foreground"
    >
      {settings.history_enabled ? (
        <aside
          aria-label={t("widget.history")}
          className={cx(
            "z-20 flex w-72 shrink-0 flex-col border-r border-border bg-surface",
            sidebarOpen ? "fixed inset-y-0 left-0 md:static" : "hidden md:flex",
          )}
        >
          <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
            <div className="flex min-w-0 items-center gap-2">
              <span
                aria-hidden="true"
                className="flex size-7 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground"
              >
                <Sparkles size={13} />
              </span>
              <span className="truncate text-sm font-semibold">{brandTitle}</span>
            </div>
            <Button
              variant="secondary"
              className="h-8 px-2.5 text-xs"
              disabled={state.busy}
              onClick={() => {
                setSidebarOpen(false);
                reset();
              }}
            >
              <SquarePen size={13} aria-hidden="true" />
              {t("widget.newChat")}
            </Button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">
            <ConversationList
              conversations={history.data}
              loading={!history.data && !history.isError}
              activeId={state.conversationId}
              busy={state.busy}
              onSelect={(id) => void selectConversation(id)}
              onDelete={deleteConversation}
            />
          </div>
          <SidebarFooter email={session.email} signInHref={signInHref} />
        </aside>
      ) : null}
      {sidebarOpen ? (
        <button
          type="button"
          aria-label={t("widget.close")}
          onClick={() => setSidebarOpen(false)}
          className="fixed inset-0 z-10 bg-black/40 md:hidden"
        />
      ) : null}
      <main className="flex min-w-0 flex-1 flex-col overflow-hidden bg-background">
        <header className="flex shrink-0 items-center gap-3 border-b border-border bg-surface/80 px-4 py-3 backdrop-blur-xs">
          {settings.history_enabled ? (
            <Button
              variant="secondary"
              className="h-8 px-2.5 md:hidden"
              onClick={() => setSidebarOpen(true)}
            >
              {t("widget.history")}
            </Button>
          ) : null}
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-sm font-semibold leading-tight">{activeTitle}</h1>
            {brandSubtitle && activeTitle === brandTitle ? (
              <p className="mt-0.5 truncate text-xs text-muted">{brandSubtitle}</p>
            ) : null}
          </div>
          {!settings.history_enabled ? (
            <Button
              variant="secondary"
              className="h-8 px-3 text-xs"
              disabled={state.busy}
              onClick={reset}
            >
              <SquarePen size={13} aria-hidden="true" />
              {t("widget.newChat")}
            </Button>
          ) : null}
        </header>
        <div className="mx-auto flex min-h-0 w-full max-w-3xl flex-1 flex-col">
          <MessageList
            messages={state.messages}
            title={brandTitle}
            welcomeMessage={appearance?.welcome_message}
            starterPrompts={appearance?.starter_prompts}
            onSelectPrompt={ask}
            onDecide={decide}
            onAnswer={answer}
          />
          <ChatComposer
            busy={state.busy}
            canStop={state.runId !== null}
            onAsk={ask}
            onStop={stop}
            refusal={state.refusal}
          />
        </div>
      </main>
    </div>
  );
}

function SidebarFooter({ email, signInHref }: { email: string | null; signInHref: string }) {
  const { t } = useTranslation();
  const { language, setLanguage } = useLanguagePreference();
  const { resolvedTheme, setPreference } = useThemePreference();
  const hydrated = useIsHydrated();
  const activeLang = hydrated ? language : fallbackLanguage;
  const isDark = hydrated ? resolvedTheme === "dark" : true;

  return (
    <div className="flex flex-col gap-2 border-t border-border p-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <div
          role="group"
          aria-label={t("nav.language")}
          className="inline-flex rounded-control border border-border bg-surface p-0.5 font-medium"
        >
          {supportedLanguages.map((lang) => (
            <button
              key={lang}
              type="button"
              aria-pressed={activeLang === lang}
              onClick={() => setLanguage(lang)}
              className={cx(
                "cursor-pointer rounded px-2 py-0.5 uppercase",
                activeLang === lang ? "bg-background text-foreground" : "text-muted",
              )}
            >
              {lang}
            </button>
          ))}
        </div>
        <label className="inline-flex cursor-pointer items-center gap-1.5 text-muted">
          <span>{t("theme.darkMode")}</span>
          <Switch
            aria-label={t("theme.darkMode")}
            checked={isDark}
            onCheckedChange={(checked) => setPreference(checked ? "dark" : "light")}
          />
        </label>
      </div>
      {email ? (
        <div className="flex items-center justify-between gap-2 pt-1">
          <span className="truncate text-muted" title={email}>
            {email}
          </span>
          <SignOutButton redirectTo={signInHref} />
        </div>
      ) : null}
    </div>
  );
}

function StandaloneSkeleton() {
  const { t } = useTranslation();
  return (
    <main
      role="status"
      aria-label={t("widget.connecting")}
      className="flex h-dvh items-center justify-center bg-surface p-6"
    >
      <div className="flex w-full max-w-lg flex-col gap-4">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-16 w-full rounded-panel" />
        <Skeleton className="h-12 w-3/4 rounded-panel" />
      </div>
    </main>
  );
}

function StandaloneNotice({
  kind,
  signInHref,
  showSignOut = false,
}: {
  kind: "not_found" | "role_not_mapped" | "unavailable";
  signInHref: string;
  showSignOut?: boolean;
}) {
  const { t } = useTranslation();
  const messages = {
    not_found: t("standalone.notFound"),
    role_not_mapped: t("standalone.roleNotMapped"),
    unavailable: t("widget.unavailable.unknown"),
  };
  const message = messages[kind];

  return (
    <main className="flex h-dvh flex-col items-center justify-center gap-4 bg-surface p-6 text-center">
      <p role="alert" className="max-w-md text-sm text-foreground">
        {message}
      </p>
      {showSignOut ? <SignOutButton redirectTo={signInHref} /> : null}
    </main>
  );
}
