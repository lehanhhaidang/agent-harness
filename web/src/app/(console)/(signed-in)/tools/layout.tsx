import type { ReactNode } from "react";

import { ToolsLayout } from "@/features/tools";

export default function Tools({ children }: { children: ReactNode }) {
  return <ToolsLayout>{children}</ToolsLayout>;
}
