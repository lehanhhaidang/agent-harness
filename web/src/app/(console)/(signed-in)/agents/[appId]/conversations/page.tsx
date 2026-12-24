import { Suspense } from "react";

import { AppConversationsPage } from "@/features/apps";

/** The open conversation is in the query string, which needs a Suspense boundary. */
export default async function AppConversations({ params }: { params: Promise<{ appId: string }> }) {
  const { appId } = await params;
  return (
    <Suspense>
      <AppConversationsPage appId={appId} />
    </Suspense>
  );
}
