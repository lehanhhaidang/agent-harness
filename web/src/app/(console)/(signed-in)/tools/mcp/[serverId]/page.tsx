import { Suspense } from "react";

import { McpServerPage } from "@/features/tools";

export default async function McpServer({ params }: { params: Promise<{ serverId: string }> }) {
  const { serverId } = await params;
  return (
    <Suspense>
      <McpServerPage serverId={serverId} />
    </Suspense>
  );
}
