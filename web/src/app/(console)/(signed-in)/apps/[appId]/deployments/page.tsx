import { DeploymentsPage } from "@/features/deployments";

export default async function AppDeployments({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return <DeploymentsPage appId={appId} />;
}
