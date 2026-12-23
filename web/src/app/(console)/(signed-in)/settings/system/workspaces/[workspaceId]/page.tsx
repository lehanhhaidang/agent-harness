import { WorkspaceModelsPage } from "@/features/system-admin";

export default async function SystemWorkspace({
  params,
}: {
  params: Promise<{ workspaceId: string }>;
}) {
  const { workspaceId } = await params;
  return <WorkspaceModelsPage workspaceId={workspaceId} />;
}
