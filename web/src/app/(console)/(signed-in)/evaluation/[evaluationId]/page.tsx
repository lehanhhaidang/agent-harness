import { EvaluationDetailPage } from "@/features/evaluation";

export default async function EvaluationDetail({
  params,
}: {
  params: Promise<{ evaluationId: string }>;
}) {
  const { evaluationId } = await params;
  return <EvaluationDetailPage evaluationId={evaluationId} />;
}
