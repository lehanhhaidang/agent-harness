import { StandaloneChatPage } from "@/features/standalone-chat";

export default async function StandalonePage({ params }: { params: Promise<{ code: string }> }) {
  const { code } = await params;
  return <StandaloneChatPage code={code} />;
}
