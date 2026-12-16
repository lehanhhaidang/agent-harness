import { ListCardSkeleton, Skeleton } from "@/shared/ui";

export default function AppSectionLoading() {
  return (
    <div aria-busy="true" className="skeleton-reveal flex flex-col gap-6">
      <div className="flex flex-col gap-1.5">
        <Skeleton className="h-6 w-36" />
        <Skeleton className="h-4 w-64 max-w-full" />
      </div>
      <ListCardSkeleton rows={4} />
    </div>
  );
}
