import { QuestionSetPage } from "@/features/evaluation";

export default async function QuestionSet({ params }: { params: Promise<{ setId: string }> }) {
  const { setId } = await params;
  return <QuestionSetPage setId={setId} />;
}
