import { Skeleton } from "@/shared/ui";

export default function ChatWidgetLoading() {
  return (
    <main aria-busy="true" className="flex h-full flex-col overflow-hidden bg-surface">
      <div className="flex items-center gap-2 border-b border-border px-4 py-3">
        <Skeleton className="h-5 w-28" />
        <Skeleton className="ml-auto h-8 w-20" />
        <Skeleton className="size-8" />
      </div>
      <div className="flex flex-1 flex-col gap-3 p-4">
        <Skeleton className="h-10 w-3/4 rounded-panel" />
        <Skeleton className="h-10 w-1/2 rounded-panel" />
      </div>
      <div className="flex items-center gap-2 border-t border-border p-3">
        <Skeleton className="h-9 flex-1" />
        <Skeleton className="h-9 w-16" />
      </div>
    </main>
  );
}
