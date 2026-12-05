import { PanelSkeleton } from "@/shared/ui";

export default function KnowledgeBaseSectionLoading() {
  return (
    <div aria-busy="true" className="flex flex-col gap-6">
      <PanelSkeleton lines={4} />
    </div>
  );
}
