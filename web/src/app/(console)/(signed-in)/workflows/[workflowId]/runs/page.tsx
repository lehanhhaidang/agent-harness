import { Suspense } from "react";

import { WorkflowRunsPage } from "@/features/workflows";

export default async function WorkflowRuns({
  params,
}: {
  params: Promise<{ workflowId: string }>;
}) {
  const { workflowId } = await params;
  return (
    <Suspense>
      <WorkflowRunsPage workflowId={workflowId} />
    </Suspense>
  );
}
