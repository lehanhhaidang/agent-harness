import {
  BookUser,
  Headset,
  Inbox,
  type LucideIcon,
  MessagesSquare,
  Newspaper,
  PenLine,
  TrendingDown,
} from "lucide-react";

export type TemplateKind = "agent" | "workflow";

export type TemplateId =
  | "shopSupport"
  | "hrAssistant"
  | "contentWriter"
  | "morningDigest"
  | "contactTriage"
  | "reviewReplies"
  | "priceWatch";

/** A starting point shown next to the workspace's own agents or workflows. Texts live under `templates.items.<id>`: `title`, `description`, `steps` (what the agent does, or the workflow's steps), and `needs` (what the admin prepares). */
export type Template = {
  id: TemplateId;
  kind: TemplateKind;
  icon: LucideIcon;
};

/** Built-in templates. Using one is not wired to the API yet: the preview only describes it. */
export const TEMPLATES: Template[] = [
  { id: "shopSupport", kind: "agent", icon: Headset },
  { id: "hrAssistant", kind: "agent", icon: BookUser },
  { id: "contentWriter", kind: "agent", icon: PenLine },
  { id: "morningDigest", kind: "workflow", icon: Newspaper },
  { id: "contactTriage", kind: "workflow", icon: Inbox },
  { id: "reviewReplies", kind: "workflow", icon: MessagesSquare },
  { id: "priceWatch", kind: "workflow", icon: TrendingDown },
];

export function templatesOf(kind: TemplateKind): Template[] {
  return TEMPLATES.filter((template) => template.kind === kind);
}
