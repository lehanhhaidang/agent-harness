import { AppRolesPage } from "@/features/apps";

export default async function AppRoles({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return <AppRolesPage appId={appId} />;
}
