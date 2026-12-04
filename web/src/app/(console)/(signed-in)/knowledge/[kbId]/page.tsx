import { DocumentsPage } from "@/features/knowledge";

export default async function KnowledgeDocuments({
  params,
}: {
  params: Promise<{ kbId: string }>;
}) {
  const { kbId } = await params;
  return <DocumentsPage kbId={kbId} />;
}
