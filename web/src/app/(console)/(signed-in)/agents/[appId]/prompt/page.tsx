import { AppPromptPage } from "@/features/apps";

export default async function AppPrompt({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return <AppPromptPage appId={appId} />;
}
