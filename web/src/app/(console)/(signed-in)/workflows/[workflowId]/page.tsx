import { WorkflowEditor } from "@/features/workflows";

export default async function Workflow({ params }: { params: Promise<{ workflowId: string }> }) {
  const { workflowId } = await params;
  return <WorkflowEditor workflowId={workflowId} />;
}
