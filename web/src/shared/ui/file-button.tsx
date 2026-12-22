"use client";

import { Upload } from "lucide-react";
import { useRef } from "react";

import { Button } from "./button";

export type FileButtonProps = {
  /** Text of the button. The browser's own file input shows text in the browser's language instead. */
  children: string;
  accept?: string;
  disabled?: boolean;
  /** Name of the chosen file, shown beside the button. */
  fileName?: string;
  onFile: (file: File) => void;
};

/** Chooses one file. Choosing the same file again calls `onFile` again. */
export function FileButton({ children, accept, disabled, fileName, onFile }: FileButtonProps) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="flex min-w-0 items-center gap-3">
      <Button variant="secondary" disabled={disabled} onClick={() => input.current?.click()}>
        <Upload size={14} aria-hidden="true" />
        {children}
      </Button>
      <input
        ref={input}
        type="file"
        hidden
        accept={accept}
        disabled={disabled}
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) onFile(file);
        }}
      />
      {fileName ? <span className="min-w-0 truncate text-sm">{fileName}</span> : null}
    </div>
  );
}
