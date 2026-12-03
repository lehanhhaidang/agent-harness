import { ChatWidget } from "@/features/chat-widget";

export default async function WidgetPage({ params }: { params: Promise<{ appCode: string }> }) {
  const { appCode } = await params;
  return <ChatWidget appCode={appCode} />;
}
