import { AppSettingsPage } from "@/features/apps";

export default async function AppSettings({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return <AppSettingsPage appId={appId} />;
}
