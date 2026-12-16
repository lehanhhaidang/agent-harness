import { AppOverviewPage } from "@/features/apps";

export default async function AppOverview({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return <AppOverviewPage appId={appId} />;
}
