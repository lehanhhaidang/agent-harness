import { PanelSkeleton, Skeleton } from "@/shared/ui";

export default function SignedInLoading() {
  return (
    <div aria-busy="true" className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <Skeleton className="h-8 w-44" />
        <Skeleton className="h-4 w-72 max-w-full" />
      </div>
      <PanelSkeleton lines={4} />
    </div>
  );
}
