import { ListCardSkeleton } from "@/shared/ui";

export default function KnowledgeSectionLoading() {
  return (
    <div aria-busy="true" className="flex flex-col gap-6">
      <ListCardSkeleton rows={4} dot={false} />
    </div>
  );
}
