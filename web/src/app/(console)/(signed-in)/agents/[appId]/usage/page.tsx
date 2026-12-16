import { AppUsagePage } from "@/features/apps";

export default async function AppUsage({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return <AppUsagePage appId={appId} />;
}
