import { ListCardSkeleton, Skeleton } from "@/shared/ui";

export default function SignedInLoading() {
  return (
    <div aria-busy="true" className="skeleton-reveal flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <Skeleton className="h-7 w-40" />
        <Skeleton className="h-4 w-72 max-w-full" />
      </div>
      <ListCardSkeleton rows={4} />
    </div>
  );
}
