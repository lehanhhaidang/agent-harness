import { DeploymentManagePage } from "@/features/deployments";

export default async function ManageDeployment({
  params,
}: {
  params: Promise<{ appId: string; deploymentId: string }>;
}) {
  const { appId, deploymentId } = await params;
  return <DeploymentManagePage appId={appId} deploymentId={deploymentId} />;
}
