import { KnowledgeSettingsPage } from "@/features/knowledge";

export default async function KnowledgeSettings({ params }: { params: Promise<{ kbId: string }> }) {
  const { kbId } = await params;
  return <KnowledgeSettingsPage kbId={kbId} />;
}
