"use client";

import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

const MAX_SHOWN = 300;

export type ToolArguments = { [name: string]: unknown };

function isObject(value: unknown): value is ToolArguments {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

type Entry = { name: string; value: unknown; at: string };

/** An HTTP request's `body` is a wrapper that means nothing to a person: its fields take its place. */
function unwrapped(name: string, value: unknown): Entry[] {
  if (name !== "body" || !isObject(value)) return [{ name, value, at: name }];
  return Object.entries(value).map(([field, inner]) => ({
    name: field,
    value: inner,
    at: `body.${field}`,
  }));
}

/**
 * The arguments of a tool call for a person who has to judge it: labels and values, never raw JSON.
 * A label is the argument's description in the tool's schema, or its own name when there is none.
 */
export function ArgumentList({
  values,
  descriptions = {},
  path = "",
}: {
  values: ToolArguments;
  /** By dotted path, for example `body.amount`. */
  descriptions?: Record<string, string>;
  path?: string;
}) {
  const { t } = useTranslation();
  const entries = Object.entries(values).flatMap(([name, value]) => unwrapped(name, value));
  if (!entries.length) return <p className="text-sm text-muted">{t("toolArguments.none")}</p>;
  return (
    <dl className="flex flex-col gap-2 text-sm">
      {entries.map(({ name, value, at: inner }) => {
        const at = path ? `${path}.${inner}` : inner;
        return (
          <div key={inner} className="flex min-w-0 flex-col gap-0.5">
            <dt className="text-xs text-muted">{descriptions[at] ?? name}</dt>
            <dd className="min-w-0 break-words">
              <ArgumentValue value={value} descriptions={descriptions} path={at} />
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function ArgumentValue({
  value,
  descriptions,
  path,
}: {
  value: unknown;
  descriptions: Record<string, string>;
  path: string;
}): ReactNode {
  const { t } = useTranslation();
  if (value === null || value === undefined || value === "") {
    return <span className="text-muted">{t("toolArguments.empty")}</span>;
  }
  if (typeof value === "boolean") return t(value ? "toolArguments.yes" : "toolArguments.no");
  if (isObject(value)) {
    return (
      <div className="border-l border-border pl-3">
        <ArgumentList values={value} descriptions={descriptions} path={path} />
      </div>
    );
  }
  if (Array.isArray(value)) {
    if (!value.length) return <span className="text-muted">{t("toolArguments.empty")}</span>;
    return (
      <ul className="flex flex-col gap-1">
        {value.map((item, index) => (
          // Arguments never change while shown, so the position identifies an item.
          <li key={index}>
            <ArgumentValue value={item} descriptions={descriptions} path={path} />
          </li>
        ))}
      </ul>
    );
  }
  return <LongText text={String(value)} />;
}

function LongText({ text }: { text: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const long = text.length > MAX_SHOWN;
  return (
    <span className="whitespace-pre-wrap">
      {long && !open ? `${text.slice(0, MAX_SHOWN)}…` : text}
      {long ? (
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="ml-1 cursor-pointer font-medium text-primary underline"
        >
          {t(open ? "toolArguments.less" : "toolArguments.more")}
        </button>
      ) : null}
    </span>
  );
}
