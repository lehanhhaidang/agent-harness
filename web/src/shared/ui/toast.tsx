"use client";

import { Toast as BaseToast } from "@base-ui/react/toast";
import type { ReactNode } from "react";

/** Shows toasts added through `useToast().add(...)` anywhere below it. */
export function ToastProvider({ children }: { children: ReactNode }) {
  return (
    <BaseToast.Provider>
      {children}
      <BaseToast.Portal>
        {/* Above the Setup Agent launcher, which sits in the same corner. */}
        <BaseToast.Viewport className="fixed right-4 bottom-20 z-50 flex w-80 flex-col gap-2">
          <ToastList />
        </BaseToast.Viewport>
      </BaseToast.Portal>
    </BaseToast.Provider>
  );
}

function ToastList() {
  const { toasts } = BaseToast.useToastManager();
  return toasts.map((toast) => (
    <BaseToast.Root
      key={toast.id}
      toast={toast}
      className="rounded-panel border border-border bg-surface p-4 shadow-md transition-[transform,opacity] duration-150 ease-out data-ending-style:translate-y-2 data-ending-style:opacity-0 data-starting-style:translate-y-2 data-starting-style:opacity-0 motion-reduce:transition-none"
    >
      <BaseToast.Content>
        <BaseToast.Title className="text-sm font-medium" />
        <BaseToast.Description className="text-sm text-muted" />
      </BaseToast.Content>
    </BaseToast.Root>
  ));
}

export const useToast = BaseToast.useToastManager;
