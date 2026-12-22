import type { Metadata } from "next";

import { WorkflowFormPage } from "@/features/workflow-form";

/** The address is a secret: keep it out of search results and out of the Referer header. */
export const metadata: Metadata = {
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default async function FormPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <WorkflowFormPage token={token} />;
}
