"use client";

import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { Button } from "@/shared/ui";

import { useSignOut } from "./session-queries";

export function SignOutButton() {
  const { t } = useTranslation();
  const router = useRouter();
  const signOut = useSignOut();
  return (
    <Button
      variant="secondary"
      disabled={signOut.isPending}
      onClick={() => signOut.mutate({}, { onSettled: () => router.replace("/sign-in") })}
    >
      {t("nav.signOut")}
    </Button>
  );
}
