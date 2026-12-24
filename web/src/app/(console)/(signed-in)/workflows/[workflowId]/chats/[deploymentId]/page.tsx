import { WorkflowDeploymentPage } from "@/features/deployments";

export default async function ManageWorkflowChat({
  params,
}: {
  params: Promise<{ workflowId: string; deploymentId: string }>;
}) {
  const { workflowId, deploymentId } = await params;
  return <WorkflowDeploymentPage workflowId={workflowId} deploymentId={deploymentId} />;
}
