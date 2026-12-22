"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, Disclosure } from "@/shared/ui";

import {
  ChoiceSetting,
  FlagSetting,
  Group,
  JsonSetting,
  NumberSetting,
  PlainSetting,
  RowList,
} from "./node-fields";
import { PathSetting } from "./path-fields";
import { list, schemaProblem, sampleProblem, draftSchema } from "./transform-config";

export type Config = Record<string, unknown>;

export function useLabel() {
  const { t } = useTranslation();
  return (name: string) => t("workflows.extras." + name, { defaultValue: name });
}

type FieldProps = {
  name: string;
  value: unknown;
  set: (v: unknown) => void;
  choices?: string[];
  kind?: string;
};

/** One setting of a data node, labelled by its name. */
export function Field({ name, value, set, choices, kind }: FieldProps) {
  const text = useLabel();
  const label = text(name);
  if (choices)
    return (
      <ChoiceSetting
        label={label}
        value={String(value ?? choices[0])}
        options={choices.map((choice) => ({ value: choice, label: text(choice) }))}
        onChange={set}
      />
    );
  switch (kind) {
    case "flag":
      return <FlagSetting label={label} value={Boolean(value)} onChange={set} />;
    case "json":
      return (
        <JsonSetting
          label={label}
          rows={2}
          value={value}
          onChange={set}
          onInvalid={() => set(undefined)}
        />
      );
    case "path":
      return <PathSetting label={label} path={value} onChange={set} />;
    case "number":
      return <NumberSetting label={label} value={value} onChange={set} />;
    default:
      return <PlainSetting label={label} value={value} onChange={set} />;
  }
}

export function SchemaEditor({ value, set }: { value: unknown; set: (v: unknown) => void }) {
  const label = useLabel();
  const [sample, setSample] = useState<unknown>({});
  const [revision, setRevision] = useState(0);
  const issue = schemaProblem(value);
  const mismatch = issue ? null : sampleProblem(value, sample);
  return (
    <>
      <JsonSetting
        key={revision}
        label={label("output_schema")}
        rows={9}
        value={value}
        onChange={set}
        onInvalid={() => set(undefined)}
        issue={{
          setting: "output_schema",
          message: issue ? `${label("unsupported")} ${issue}` : null,
        }}
      />
      <Disclosure variant="inline" title={label("trySample")}>
        <JsonSetting
          label={label("example")}
          value={sample}
          onChange={setSample}
          onInvalid={() => setSample(undefined)}
        />
        <Button
          variant="secondary"
          disabled={sample === undefined}
          onClick={() => {
            set(draftSchema(sample));
            setRevision(revision + 1);
          }}
        >
          {label("infer")}
        </Button>
        {!issue && sample !== undefined ? (
          <p role="status" className={mismatch ? "text-xs text-danger" : "text-xs text-muted"}>
            {mismatch ? label("mismatch") + " " + mismatch : label("valid")}
          </p>
        ) : null}
      </Disclosure>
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
  return (
    <Group label={label(name)}>
      <RowList
        items={list(values)}
        blank={() => structuredClone(initial)}
        onChange={set}
        render={render}
      />
    </Group>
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
