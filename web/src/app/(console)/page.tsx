import { redirect } from "next/navigation";

import { ROUTES } from "@/shared/routes";

/** The Admin UI has no public page: its session guard sends the visitor on to setup, sign-in, or their chats. */
export default function RootPage() {
  redirect(ROUTES.agents);
}
