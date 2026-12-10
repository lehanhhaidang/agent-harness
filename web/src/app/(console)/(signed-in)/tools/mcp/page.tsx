import { Suspense } from "react";

import { McpServersPage } from "@/features/tools";

/** The page reads the result of a sign-in from the query string, which needs a Suspense boundary. */
export default function McpServers() {
  return (
    <Suspense>
      <McpServersPage />
    </Suspense>
  );
}
