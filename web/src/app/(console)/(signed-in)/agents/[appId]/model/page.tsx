import { AppModelPage } from "@/features/apps";

export default async function AppModel({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return <AppModelPage appId={appId} />;
}
