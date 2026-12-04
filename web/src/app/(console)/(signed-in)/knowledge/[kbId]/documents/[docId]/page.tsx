import { SegmentsPage } from "@/features/knowledge";

export default async function KnowledgeSegments({
  params,
}: {
  params: Promise<{ kbId: string; docId: string }>;
}) {
  const { kbId, docId } = await params;
  return <SegmentsPage kbId={kbId} docId={docId} />;
}
