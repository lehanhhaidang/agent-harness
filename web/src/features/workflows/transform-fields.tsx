"use client";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { droppedPath, parsePath } from "./rule-settings";
import { handlesOf } from "./graph";
import type { SettingsProps } from "./node-settings";
import { list, record, schemaProblem, sampleProblem, draftSchema } from "./transform-config";

export type Config = Record<string, unknown>;
export const control = "w-full rounded-control border border-border bg-surface px-2 py-1.5 text-sm";
export function useLabel() {
  const { t } = useTranslation();
  return (name: string) => t("workflows.extras." + name, { defaultValue: name });
}

export function display(path: unknown) {
  return list(path)
    .map((v) =>
      typeof v === "number"
        ? String(v)
        : String(v)
            .replace(/([.\\])/g, "\\$1")
            .replace(/^(\d+)$/, "\\$1"),
    )
    .join(".");
}

type FieldProps = {
  name: string;
  value: unknown;
  set: (v: unknown) => void;
  choices?: string[];
  kind?: string;
  options?: string[];
  bind?: (source: { node_key: string; port: string; path: (string | number)[] }) => void;
};
export function Field({ name, value, set, choices, kind, options, bind }: FieldProps) {
  const label = useLabel();
  const id = useId();
  const [editing, setEditing] = useState<string | null>(null);
  if (kind === "flag")
    return (
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={Boolean(value)} onChange={(e) => set(e.target.checked)} />
        {label(name)}
      </label>
    );
  if (choices)
    return (
      <label className="text-sm">
        {label(name)}
        <select
          className={control}
          value={String(value ?? choices[0])}
          onChange={(e) => set(e.target.value)}
        >
          {choices.map((c) => (
            <option key={c} value={c}>
              {label(c)}
            </option>
          ))}
        </select>
      </label>
    );
  if (kind === "json") return <JsonField name={name} value={value} set={set} />;
  if (kind === "area")
    return (
      <label className="text-sm">
        {label(name)}
        <textarea
          className={control + " font-mono"}
          rows={6}
          value={String(value ?? "")}
          onChange={(e) => set(e.target.value)}
        />
      </label>
    );
  return (
    <label className="text-sm">
      {label(name)}
      <input
        className={control}
        type={kind === "number" ? "number" : "text"}
        list={options ? id : undefined}
        value={kind === "path" ? (editing ?? display(value)) : String(value ?? "")}
        onBlur={() => setEditing(null)}
        onDragOver={kind === "path" ? (event) => event.preventDefault() : undefined}
        onDrop={
          kind === "path"
            ? (event) => {
                event.preventDefault();
                const data = droppedPath(
                  event.dataTransfer.getData("application/x-workflow-binding"),
                );
                if (!data) return;
                const { node_key, port, path } = data;
                setEditing(null);
                if (bind) {
                  bind({ node_key, port, path });
                  return;
                }
                const index = path.findIndex((k) => typeof k === "number");
                const relative = path.slice(index + 1);
                set(index >= 0 && relative[0] === "json" ? relative.slice(1) : relative);
              }
            : undefined
        }
        onChange={(e) => {
          if (kind === "number") set(e.target.value === "" ? "" : e.target.valueAsNumber);
          else if (kind === "path") {
            setEditing(e.target.value);
            set(parsePath(e.target.value));
          } else set(e.target.value);
        }}
      />
      {options ? (
        <datalist id={id}>
          {options.map((s) => (
            <option key={s} value={s} />
          ))}
        </datalist>
      ) : null}
    </label>
  );
}

function JsonField({ name, value, set }: FieldProps) {
  const label = useLabel();
  const [draft, change] = useState<string | null>(null);
  const [invalid, mark] = useState(false);
  return (
    <label className="text-sm">
      {label(name)}
      <textarea
        rows={name === "value" ? 2 : 9}
        className={control + " font-mono"}
        value={draft ?? JSON.stringify(value ?? null, null, 2)}
        aria-invalid={invalid}
        onChange={(e) => {
          const raw = e.target.value;
          change(raw);
          try {
            set(JSON.parse(raw));
            mark(false);
          } catch {
            mark(true);
            set(undefined);
          }
        }}
        onBlur={() => {
          if (!invalid) change(null);
        }}
      />
      {invalid ? <span className="text-danger">{label("invalid")}</span> : null}
    </label>
  );
}

export function SchemaEditor({ value, set }: { value: unknown; set: (v: unknown) => void }) {
  const label = useLabel();
  const [sample, update] = useState<unknown>({});
  const [revision, bump] = useState(0);
  const issue = schemaProblem(value);
  const mismatch = issue ? null : sampleProblem(value, sample);
  return (
    <>
      <JsonField key={revision} name="output_schema" value={value} set={set} />
      {issue ? (
        <p className="text-danger text-xs">
          {label("unsupported")} {issue}
        </p>
      ) : null}
      <details className="text-sm">
        <summary>{label("trySample")}</summary>
        <JsonField name="example" value={sample} set={update} />
        <button
          type="button"
          className={control}
          disabled={sample === undefined}
          onClick={() => {
            set(draftSchema(sample));
            bump(revision + 1);
          }}
        >
          {label("infer")}
        </button>
        {!issue && sample !== undefined ? (
          <p role="status" className={mismatch ? "text-danger" : "text-muted"}>
            {mismatch ? label("mismatch") + " " + mismatch : label("valid")}
          </p>
        ) : null}
      </details>
    </>
  );
}

export function Source({ settings, variables, upstream, onChange }: SettingsProps) {
  const source = record(settings.source);
  const owner = upstream?.find((node) => node.key === source.node_key);
  const handles = owner ? handlesOf(owner) : ["out"];
  const ports = Array.from(new Set(["out", ...handles]));
  return (
    <>
      <Field
        name="source"
        kind="path"
        options={variables}
        bind={(binding) => onChange({ ...settings, source: binding })}
        value={source.node_key ? [source.node_key, ...list(source.path)] : []}
        set={(value) => {
          const [node_key, ...path] = list(value);
          onChange({
            ...settings,
            source: {
              node_key: String(node_key ?? ""),
              path,
              port: node_key === source.node_key ? source.port : "out",
            },
          });
        }}
      />
      {ports.length > 1 ? (
        <Field
          name="port"
          value={source.port}
          choices={ports}
          set={(port) => onChange({ ...settings, source: { ...source, port } })}
        />
      ) : null}
    </>
  );
}

export function Repeat({
  name,
  values,
  initial,
  set,
  render,
}: {
  name: string;
  values: unknown;
  initial: unknown;
  set: (v: unknown[]) => void;
  render: (row: unknown, save: (v: unknown) => void) => React.ReactNode;
}) {
  const label = useLabel();
  const rows = list(values);
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="text-sm font-medium">{label(name)}</legend>
      {rows.map((row, i) => (
        <div key={i} className="flex flex-col gap-2 rounded-control border border-border p-2">
          {render(row, (next) => set(rows.map((prev, j) => (i === j ? next : prev))))}
          <button
            type="button"
            className="self-end text-xs text-danger"
            onClick={() => set(rows.filter((_, j) => i !== j))}
          >
            {label("deleteRow")}
          </button>
        </div>
      ))}
      <button
        className={control}
        type="button"
        onClick={() => set([...rows, structuredClone(initial)])}
      >
        {label("add")} · {label(name)}
      </button>
    </fieldset>
  );
}

export function fields(settings: Config, onChange: (v: Config) => void) {
  return (name: string, kind?: string | string[]) => (
    <Field
      key={name}
      name={name}
      kind={typeof kind === "string" ? kind : undefined}
      choices={Array.isArray(kind) ? kind : undefined}
      value={settings[name]}
      set={(v) => onChange({ ...settings, [name]: v })}
    />
  );
}
