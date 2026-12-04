import { RetrievalTestPage } from "@/features/knowledge";

export default async function KnowledgeRetrievalTest({
  params,
}: {
  params: Promise<{ kbId: string }>;
}) {
  const { kbId } = await params;
  return <RetrievalTestPage kbId={kbId} />;
}
