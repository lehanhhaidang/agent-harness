import type { Metadata } from "next";

import { WorkflowAnswerPage } from "@/features/workflow-form";

/** The address is a secret: keep it out of search results and out of the Referer header. */
export const metadata: Metadata = {
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

type Props = {
  params: Promise<{ token: string }>;
  searchParams: Promise<{ approved?: string | string[] }>;
};

export default async function AnswerPage({ params, searchParams }: Props) {
  const { token } = await params;
  const { approved } = await searchParams;
  const pressed = approved === "true" ? true : approved === "false" ? false : undefined;
  return <WorkflowAnswerPage token={token} approved={pressed} />;
}
