"use client";

import { useRef, useState } from "react";

import type { FieldIssue } from "./field-issues";
import { Group, PlainSetting, RowList, TextSetting } from "./node-fields";

type Pair = { id: number; name: string; value: string };

function pairsOf(value: unknown): Pair[] {
  const entries = value && typeof value === "object" ? Object.entries(value) : [];
  return entries.map(([name, item], id) => ({ id, name, value: String(item) }));
}

function recordOf(pairs: Pair[]): Record<string, string> {
  const result: Record<string, string> = {};
  for (const { name, value } of pairs) if (name && !(name in result)) result[name] = value;
  return result;
}

/** Names with values that may hold variables, such as a tool's arguments or a request's headers. */
export function PairsSetting({
  label,
  hint,
  issue,
  nameLabel,
  valueLabel,
  names,
  value,
  variables,
  inputKey,
  onChange,
}: {
  label: string;
  hint?: string;
  issue?: FieldIssue;
  nameLabel: string;
  valueLabel: string;
  /** The names worth offering, when only some are accepted. */
  names?: readonly string[];
  value: unknown;
  variables: string[];
  /** Changes when another node is shown; also use it as this component's `key`. */
  inputKey: string;
  onChange: (value: Record<string, string>) => void;
}) {
  // Rows keep their own identity, so empty or briefly equal names do not collapse them, and removing one row does
  // not move the text editors after it.
  const [rows, setRows] = useState<Pair[]>(() => pairsOf(value));
  const nextId = useRef(rows.length);
  return (
    <Group label={label} hint={hint} issue={issue}>
      {names ? (
        <datalist id={`${inputKey}-names`}>
          {names.map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>
      ) : null}
      <RowList
        items={rows}
        keyOf={(row) => row.id}
        blank={() => {
          const id = nextId.current;
          nextId.current += 1;
          return { id, name: "", value: "" };
        }}
        onChange={(next) => {
          setRows(next);
          onChange(recordOf(next));
        }}
        render={(row, change) => (
          <>
            <PlainSetting
              label={nameLabel}
              value={row.name}
              onChange={(name) => change({ ...row, name })}
              className="font-mono"
              list={names ? `${inputKey}-names` : undefined}
            />
            <TextSetting
              inputKey={`${inputKey}:${row.id}`}
              label={valueLabel}
              value={row.value}
              variables={variables}
              onChange={(text) => change({ ...row, value: text })}
            />
          </>
        )}
      />
    </Group>
  );
}
