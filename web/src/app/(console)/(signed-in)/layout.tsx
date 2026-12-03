import type { ReactNode } from "react";

import { ConsoleShell } from "@/features/console-shell";

export default function SignedInLayout({ children }: { children: ReactNode }) {
  return <ConsoleShell>{children}</ConsoleShell>;
}
