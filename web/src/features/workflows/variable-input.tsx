"use client";

import { LexicalComposer } from "@lexical/react/LexicalComposer";
import { ContentEditable } from "@lexical/react/LexicalContentEditable";
import { LexicalErrorBoundary } from "@lexical/react/LexicalErrorBoundary";
import { HistoryPlugin } from "@lexical/react/LexicalHistoryPlugin";
import { OnChangePlugin } from "@lexical/react/LexicalOnChangePlugin";
import { PlainTextPlugin } from "@lexical/react/LexicalPlainTextPlugin";
import {
  LexicalTypeaheadMenuPlugin,
  MenuOption,
  type MenuTextMatch,
} from "@lexical/react/LexicalTypeaheadMenuPlugin";
import { useLexicalTextEntity } from "@lexical/react/useLexicalTextEntity";
import {
  $createLineBreakNode,
  $createParagraphNode,
  $createTextNode,
  $getRoot,
  type EditorConfig,
  type NodeKey,
  type SerializedTextNode,
  TextNode,
} from "lexical";
import { useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";

import { cx, inputClassName } from "@/shared/ui";

const VARIABLE = /\{\{\s*[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*\s*\}\}/;
const TRIGGER = /\{\{([A-Za-z0-9_.]*)$/;
const MAX_SHOWN = 12;

/**
 * A variable such as `{{fetch.text}}`, shown as a chip and deleted as one piece. The setting is still plain text, so
 * it reads the same in the API and the run records (spec P4-06, item 3).
 */
class VariableNode extends TextNode {
  static getType() {
    return "variable";
  }

  static clone(node: VariableNode) {
    return new VariableNode(node.__text, node.__key);
  }

  constructor(text: string, key?: NodeKey) {
    super(text, key);
  }

  createDOM(config: EditorConfig) {
    const element = super.createDOM(config);
    element.className = "rounded bg-primary/10 px-1 font-mono text-[0.85em] text-primary";
    return element;
  }

  static importJSON(json: SerializedTextNode) {
    return $createVariableNode(json.text);
  }

  exportJSON(): SerializedTextNode {
    return { ...super.exportJSON(), type: "variable", version: 1 };
  }

  isTextEntity(): true {
    return true;
  }

  canInsertTextBefore() {
    return false;
  }

  canInsertTextAfter() {
    return false;
  }
}

function $createVariableNode(text: string) {
  return new VariableNode(text).setMode("token");
}

class VariableOption extends MenuOption {
  constructor(readonly name: string) {
    super(name);
  }
}

function createVariableFromText(node: TextNode) {
  return $createVariableNode(node.getTextContent());
}

function matchVariable(text: string) {
  const found = VARIABLE.exec(text);
  return found ? { start: found.index, end: found.index + found[0].length } : null;
}

function VariableChips() {
  // Stable references keep useLexicalTextEntity from re-registering on every render,
  // which would mark text dirty and pull DOM focus back into this editor.
  useLexicalTextEntity<VariableNode>(matchVariable, VariableNode, createVariableFromText);
  return null;
}

function triggerOf(text: string): MenuTextMatch | null {
  const found = TRIGGER.exec(text);
  if (!found) return null;
  return {
    leadOffset: found.index,
    matchingString: found[1] ?? "",
    replaceableString: found[0],
  };
}

function VariableMenu({ variables }: { variables: string[] }) {
  const { t } = useTranslation();
  const noVariables = t("workflows.noVariables");
  const noMatch = t("workflows.noMatchingVariable");
  const [query, setQuery] = useState<string | null>(null);
  const options = useMemo(
    () =>
      variables
        .filter((name) => !query || name.toLowerCase().includes(query.toLowerCase()))
        .slice(0, MAX_SHOWN)
        .map((name) => new VariableOption(name)),
    [variables, query],
  );
  return (
    <LexicalTypeaheadMenuPlugin<VariableOption>
      options={options}
      onQueryChange={setQuery}
      triggerFn={triggerOf}
      onSelectOption={(option, replaced, close) => {
        const chip = $createVariableNode(`{{${option.name}}}`);
        replaced?.replace(chip);
        // A chip is one piece: with the caret left inside it, the next key would replace it. Go on after a space.
        const after = $createTextNode(" ");
        chip.insertAfter(after);
        after.select(1, 1);
        close();
      }}
      menuRenderFn={(anchor, { selectedIndex, selectOptionAndCleanUp, setHighlightedIndex }) => {
        if (!anchor.current) return null;
        if (!options.length) {
          return createPortal(
            <p className="z-50 mt-6 w-64 rounded-control border border-border bg-surface p-2 text-xs text-muted shadow-lg">
              {variables.length ? noMatch : noVariables}
            </p>,
            anchor.current,
          );
        }
        return createPortal(
          <ul
            role="listbox"
            className="z-50 mt-6 max-h-60 w-64 overflow-y-auto rounded-control border border-border bg-surface p-1 text-xs shadow-lg"
          >
            {options.map((option, index) => (
              <li
                key={option.key}
                role="option"
                aria-selected={index === selectedIndex}
                ref={(element) => option.setRefElement(element)}
                onMouseEnter={() => setHighlightedIndex(index)}
                onMouseDown={(event) => {
                  event.preventDefault();
                  selectOptionAndCleanUp(option);
                }}
                className={cx(
                  "cursor-pointer rounded px-2 py-1 font-mono",
                  index === selectedIndex && "bg-foreground/8",
                )}
              >
                {option.name}
              </li>
            ))}
          </ul>,
          anchor.current,
        );
      }}
    />
  );
}

function initialState(value: string) {
  return () => {
    const paragraph = $createParagraphNode();
    const lines = value.split("\n");
    lines.forEach((line, index) => {
      if (index > 0) paragraph.append($createLineBreakNode());
      if (line) paragraph.append($createTextNode(line));
    });
    $getRoot().append(paragraph);
  };
}

/** Text with `{{node.field}}` variables. Typing `{{` lists the variables this node may read. */
export function VariableInput({
  id,
  label,
  value,
  variables,
  onChange,
  multiline = false,
  placeholder,
  invalid = false,
}: {
  id?: string;
  /** The accessible name: a visible label cannot point at an editable element that is not a form control. */
  label?: string;
  value: string;
  variables: string[];
  onChange: (value: string) => void;
  multiline?: boolean;
  placeholder?: string;
  invalid?: boolean;
}) {
  const config = {
    namespace: "workflow-variable-input",
    nodes: [VariableNode],
    editorState: initialState(value),
    onError: (error: Error) => {
      throw error;
    },
  };
  return (
    <LexicalComposer initialConfig={config}>
      <div className="relative">
        <PlainTextPlugin
          contentEditable={
            <ContentEditable
              id={id}
              aria-label={label}
              aria-invalid={invalid || undefined}
              aria-multiline={multiline}
              className={cx(
                inputClassName,
                "h-auto leading-5 break-words whitespace-pre-wrap",
                multiline ? "min-h-24 py-2" : "min-h-9 py-[7px]",
                invalid && "border-danger",
              )}
            />
          }
          placeholder={
            placeholder ? (
              <span className="pointer-events-none absolute top-[7px] left-3 text-sm leading-5 text-muted">
                {placeholder}
              </span>
            ) : null
          }
          ErrorBoundary={LexicalErrorBoundary}
        />
        <HistoryPlugin />
        <VariableChips />
        <VariableMenu variables={variables} />
        <OnChangePlugin
          ignoreSelectionChange
          onChange={(state) => state.read(() => onChange($getRoot().getTextContent()))}
        />
      </div>
    </LexicalComposer>
  );
}
