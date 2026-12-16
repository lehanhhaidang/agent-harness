import { AppToolsPage } from "@/features/apps";

export default async function AppTools({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return <AppToolsPage appId={appId} />;
}
