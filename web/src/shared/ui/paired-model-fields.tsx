"use client";

import { useRef, useState, type FocusEvent, type KeyboardEvent, type ReactNode } from "react";

import { Field, FieldControl } from "./field";
import { SelectField, type SelectOption } from "./select";
import { FieldSkeleton } from "./skeleton";

export type PairedModelValue = {
  provider: string | null;
  model: string | null;
};

export type PairedModelFieldsProps = {
  provider?: string | null;
  model?: string | null;
  loading: boolean;
  emptyLabel: string;
  options: readonly SelectOption[];
  providerLabel: ReactNode;
  providerDescription?: ReactNode;
  modelLabel: ReactNode;
  modelDescription?: ReactNode;
  modelPlaceholder?: string;
  onCommit?: (next: PairedModelValue) => void;
  onChange?: (next: PairedModelValue) => void;
};

/**
 * Paired `(provider, model)` controls shared by chat models and embedding models.
 * Selecting the empty option clears both and commits immediately; selecting a provider
 * focuses the model input if empty and commits once focus leaves the pair (or on Enter).
 */
export function PairedModelFields(props: PairedModelFieldsProps) {
  const { provider, model, loading, emptyLabel, options, onCommit, onChange } = props;
  const { providerLabel, providerDescription, modelLabel, modelDescription, modelPlaceholder } =
    props;
  const groupRef = useRef<HTMLDivElement>(null);
  const modelRef = useRef<HTMLInputElement>(null);
  const [selectedProvider, setSelectedProvider] = useState(provider ?? "");
  const [modelText, setModelText] = useState(model ?? "");
  const [prev, setPrev] = useState({ provider, model });

  if (prev.provider !== provider || prev.model !== model) {
    setPrev({ provider, model });
    setSelectedProvider(provider ?? "");
    setModelText(model ?? "");
  }

  function commitIfComplete(nextProvider: string, nextModel: string) {
    if (!onCommit) return;
    const trimmed = nextModel.trim();
    const normalized: PairedModelValue =
      nextProvider === ""
        ? { provider: null, model: null }
        : { provider: nextProvider, model: trimmed || null };
    if ((normalized.provider === null) !== (normalized.model === null)) return;
    if (normalized.provider === (provider ?? null) && normalized.model === (model ?? null)) return;
    onCommit(normalized);
  }

  function notifyChange(nextProvider: string, nextModel: string) {
    if (!onChange) return;
    const trimmed = nextModel.trim();
    onChange(
      nextProvider === ""
        ? { provider: null, model: null }
        : { provider: nextProvider, model: trimmed || null },
    );
  }

  function handleProviderChange(next: string) {
    setSelectedProvider(next);
    if (next === "") {
      setModelText("");
      notifyChange("", "");
      commitIfComplete("", "");
      return;
    }
    notifyChange(next, modelText);
    if (!modelText.trim()) requestAnimationFrame(() => modelRef.current?.focus());
  }

  function handleBlur(event: FocusEvent<HTMLDivElement>) {
    const group = event.currentTarget;
    if (group.contains(event.relatedTarget as Node) || group.querySelector("[data-popup-open]")) {
      return;
    }
    commitIfComplete(selectedProvider, modelText);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter" && onCommit) {
      event.preventDefault();
      commitIfComplete(selectedProvider, modelText);
    }
  }

  return (
    <div ref={groupRef} onBlur={handleBlur} className="grid gap-4 sm:grid-cols-2">
      {loading ? (
        <FieldSkeleton
          name="provider"
          defaultValue={selectedProvider}
          label={providerLabel}
          description={providerDescription}
        />
      ) : (
        <SelectField
          name="provider"
          label={providerLabel}
          description={providerDescription}
          value={selectedProvider}
          onValueChange={handleProviderChange}
          onOpenChange={(open) => {
            if (!open) {
              requestAnimationFrame(() => {
                if (groupRef.current && !groupRef.current.contains(document.activeElement)) {
                  commitIfComplete(selectedProvider, modelText);
                }
              });
            }
          }}
          options={[{ value: "", label: emptyLabel }, ...options]}
        />
      )}
      <Field label={modelLabel} description={modelDescription}>
        <FieldControl
          ref={modelRef}
          name="model"
          maxLength={200}
          value={modelText}
          onChange={(event) => {
            setModelText(event.target.value);
            notifyChange(selectedProvider, event.target.value);
          }}
          disabled={onCommit || onChange ? selectedProvider === "" : false}
          placeholder={modelPlaceholder}
          onKeyDown={handleKeyDown}
        />
      </Field>
    </div>
  );
}
