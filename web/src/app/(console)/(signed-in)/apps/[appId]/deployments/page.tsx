import { AppDeploymentsPage } from "@/features/apps";

export default async function AppDeployments({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return <AppDeploymentsPage appId={appId} />;
}
