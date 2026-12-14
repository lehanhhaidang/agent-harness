"use client";

import type { ComponentProps } from "react";
import { LogOut } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { Button } from "@/shared/ui";

import { useSignOut } from "./session-queries";

export function SignOutButton({
  redirectTo = "/sign-in",
  compact = false,
  ...rest
}: {
  redirectTo?: string;
  compact?: boolean;
} & Omit<ComponentProps<typeof Button>, "children" | "onClick" | "variant" | "disabled">) {
  const { t } = useTranslation();
  const router = useRouter();
  const signOut = useSignOut();
  const label = t("nav.signOut");

  if (compact) {
    return (
      <Button
        {...rest}
        variant="ghost"
        className="size-8 px-0"
        aria-label={label}
        disabled={signOut.isPending}
        onClick={() => signOut.mutate({}, { onSettled: () => router.replace(redirectTo) })}
      >
        <LogOut size={15} aria-hidden="true" />
      </Button>
    );
  }

  return (
    <Button
      {...rest}
      variant="secondary"
      disabled={signOut.isPending}
      onClick={() => signOut.mutate({}, { onSettled: () => router.replace(redirectTo) })}
    >
      <LogOut size={14} aria-hidden="true" />
      {label}
    </Button>
  );
}
