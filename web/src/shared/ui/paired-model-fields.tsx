"use client";

import { useRef, useState, type FocusEvent, type KeyboardEvent, type ReactNode } from "react";

import { ComboboxInput } from "./combobox";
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
  modelSuggestions?: readonly string[];
  modelSuggestionsByProvider?: Readonly<Record<string, readonly string[]>>;
  modelPlaceholdersByProvider?: Readonly<Record<string, string | undefined>>;
  /** Providers whose models cannot be typed, added, or removed: only these can be chosen. */
  fixedModelsByProvider?: Readonly<Record<string, readonly string[]>>;
  onAddModel?: (provider: string, model: string) => void;
  onRemoveModel?: (provider: string, model: string) => void;
  onCommit?: (next: PairedModelValue) => void;
  onChange?: (next: PairedModelValue) => void;
};

/**
 * Paired `(provider, model)` controls shared by chat models and embedding models.
 * Selecting the empty option clears both and commits immediately; selecting a provider
 * focuses the model input if empty and commits once focus leaves the pair (or on Enter).
 * When `modelSuggestions` is provided, renders the shared `ComboboxInput`.
 */
export function PairedModelFields(props: PairedModelFieldsProps) {
  const { provider, model, loading, emptyLabel, options, onCommit, onChange } = props;
  const {
    providerLabel,
    providerDescription,
    modelLabel,
    modelDescription,
    modelPlaceholder,
    modelSuggestions,
    modelSuggestionsByProvider,
    modelPlaceholdersByProvider,
    fixedModelsByProvider,
    onAddModel,
    onRemoveModel,
  } = props;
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

  const activeSuggestions = modelSuggestionsByProvider
    ? (modelSuggestionsByProvider[selectedProvider] ?? [])
    : (modelSuggestions ?? []);
  const activePlaceholder = modelPlaceholdersByProvider?.[selectedProvider] ?? modelPlaceholder;
  const fixedModels = fixedModelsByProvider?.[selectedProvider];
  const hasSuggestions = Boolean(
    modelSuggestionsByProvider ? selectedProvider !== "" : activeSuggestions.length > 0,
  );
  const modelDisabled = onCommit || onChange ? selectedProvider === "" : false;

  function maybeAddModel(targetProvider: string, targetModel: string) {
    if (!onAddModel || !targetProvider || !targetModel) return;
    if (fixedModelsByProvider?.[targetProvider]) return;
    if (!activeSuggestions.includes(targetModel)) {
      onAddModel(targetProvider, targetModel);
    }
  }

  function commitIfComplete(nextProvider: string, nextModel: string) {
    const trimmed = nextModel.trim();
    // An unchanged choice is not a new model: adding it would bring back one just removed from the list.
    const changed = nextProvider !== (provider ?? "") || trimmed !== (model ?? "");
    if (nextProvider && trimmed && changed) maybeAddModel(nextProvider, trimmed);
    if (!onCommit) return;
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
    const fixed = fixedModelsByProvider?.[next];
    if (fixed) {
      const chosen = fixed.includes(modelText) ? modelText : (fixed[0] ?? "");
      setModelText(chosen);
      notifyChange(next, chosen);
      commitIfComplete(next, chosen);
      return;
    }
    if (fixedModels) {
      // A name lent by one provider means nothing to another.
      setModelText("");
      notifyChange(next, "");
      requestAnimationFrame(() => modelRef.current?.focus());
      return;
    }
    const suggested = modelSuggestionsByProvider?.[next];
    if (activeSuggestions.includes(modelText) && suggested && !suggested.includes(modelText)) {
      // The old provider's own model name; the new one spells its models differently.
      const replacement = suggested[0] ?? "";
      setModelText(replacement);
      notifyChange(next, replacement);
      if (!replacement) requestAnimationFrame(() => modelRef.current?.focus());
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
          onOpenChange={(isOpen) => {
            if (!isOpen) {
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
      {fixedModels ? (
        <SelectField
          name="model"
          label={modelLabel}
          description={modelDescription}
          value={modelText}
          onValueChange={(next) => {
            setModelText(next);
            notifyChange(selectedProvider, next);
            commitIfComplete(selectedProvider, next);
          }}
          options={modelOptions(fixedModels, modelText)}
        />
      ) : (
        <Field label={modelLabel} description={modelDescription}>
          {hasSuggestions ? (
            <ComboboxInput
              ref={modelRef}
              name="model"
              maxLength={200}
              value={modelText}
              options={activeSuggestions}
              disabled={modelDisabled}
              placeholder={activePlaceholder}
              onValueChange={(next) => {
                setModelText(next);
                notifyChange(selectedProvider, next);
              }}
              onSelectOption={(item) => commitIfComplete(selectedProvider, item)}
              onRemoveOption={
                onRemoveModel ? (item) => onRemoveModel(selectedProvider, item) : undefined
              }
              onCommit={onCommit ? (val) => commitIfComplete(selectedProvider, val) : undefined}
            />
          ) : (
            <FieldControl
              ref={modelRef}
              name="model"
              maxLength={200}
              value={modelText}
              onChange={(event) => {
                setModelText(event.target.value);
                notifyChange(selectedProvider, event.target.value);
              }}
              disabled={modelDisabled}
              placeholder={activePlaceholder}
              onKeyDown={handleKeyDown}
            />
          )}
        </Field>
      )}
    </div>
  );
}

/** The choices of a fixed list. A chosen model that is no longer in it stays visible. */
export function modelOptions(models: readonly string[], chosen: string): SelectOption[] {
  const all = chosen && !models.includes(chosen) ? [...models, chosen] : models;
  return all.map((model) => ({ value: model, label: model }));
}

/** The model that goes with a newly chosen provider, when some providers offer a fixed list. */
export function modelForProvider(
  providers: readonly { name: string; model_placeholder?: string; models?: readonly string[] }[],
  change: { from: string; to: string; model: string },
): string {
  const next = providers.find((item) => item.name === change.to);
  if (next?.models?.length) {
    return next.models.includes(change.model) ? change.model : (next.models[0] ?? "");
  }
  const leavesFixedList = providers.find((item) => item.name === change.from)?.models?.length;
  return (leavesFixedList ? "" : change.model) || next?.model_placeholder || "";
}
