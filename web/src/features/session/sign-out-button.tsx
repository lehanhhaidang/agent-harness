"use client";

import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { Button } from "@/shared/ui";

import { useSignOut } from "./session-queries";

export function SignOutButton({ redirectTo = "/sign-in" }: { redirectTo?: string }) {
  const { t } = useTranslation();
  const router = useRouter();
  const signOut = useSignOut();
  return (
    <Button
      variant="secondary"
      disabled={signOut.isPending}
      onClick={() => signOut.mutate({}, { onSettled: () => router.replace(redirectTo) })}
    >
      {t("nav.signOut")}
    </Button>
  );
}
