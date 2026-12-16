import { AppKnowledgePage } from "@/features/apps";

export default async function AppKnowledge({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return <AppKnowledgePage appId={appId} />;
}
