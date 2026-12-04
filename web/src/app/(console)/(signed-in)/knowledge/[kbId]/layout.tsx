import type { ReactNode } from "react";

import { KnowledgeBaseLayout } from "@/features/knowledge";

export default async function KnowledgeBase({
  params,
  children,
}: {
  params: Promise<{ kbId: string }>;
  children: ReactNode;
}) {
  const { kbId } = await params;
  return <KnowledgeBaseLayout kbId={kbId}>{children}</KnowledgeBaseLayout>;
}
