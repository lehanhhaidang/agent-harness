import { AppDetailPage } from "@/features/apps";

export default async function AppDetail({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return <AppDetailPage appId={appId} />;
}
