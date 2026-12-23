import { redirect } from "next/navigation";

import { ROUTES } from "@/shared/routes";

export default function Settings() {
  redirect(ROUTES.settingsGeneral);
}
