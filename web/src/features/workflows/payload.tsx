"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ChevronLeft, ChevronRight, Copy, Braces, Table2, ListTree } from "lucide-react";
import { cx } from "@/shared/ui";

type Path = (string | number)[];
type Data = Record<string, unknown>;
type Props = {
  value?: Data;
  source: string;
  port: string;
  path?: Path;
  focus?: { index: number; field?: Path };
};
const SIZE = 50;
const views = { schema: ListTree, table: Table2, json: Braces };
function object(value: unknown): value is Data {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function at(value: unknown, path: Path): unknown {
  for (const key of path) {
    if (Array.isArray(value) && typeof key === "number") value = value[key];
    else if (object(value) && typeof key === "string" && Object.hasOwn(value, key))
      value = value[key];
    else return undefined;
  }
  return value;
}
function arrays(data: Data, prefix: Path = []): Path[] {
  return Object.entries(data).flatMap(([key, v]) => {
    const path = [...prefix, key];
    if (Array.isArray(v)) return [path];
    return object(v) ? arrays(v, path) : [];
  });
}
function rowId(item: unknown, index: number) {
  return object(item) && typeof item.id === "string" && Array.isArray(item.sources)
    ? item.id
    : String(index);
}
function label(path: Path) {
  return path
    .map((k) =>
      typeof k === "number"
        ? "[" + k + "]"
        : /^\w+$/.test(k)
          ? "." + k
          : "[" + JSON.stringify(k) + "]",
    )
    .join("")
    .replace(/^\./, "");
}

export function Payload(props: Props) {
  const { value, source, port, focus } = props;
  const { t } = useTranslation();
  const [view, setView] = useState<keyof typeof views>("schema");
  const [collection, setCollection] = useState("");
  const [selected, select] = useState<string>();
  const [copied, setCopied] = useState("");
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (focus) panel.current?.scrollIntoView?.({ block: "nearest" });
  }, [focus]);
  if (!value)
    return (
      <p className="text-xs text-muted">
        {t(focus ? "workflows.editor.unavailable" : "workflows.editor.empty")}
      </p>
    );
  const paths = arrays(value);
  const path =
    paths.find((p) => JSON.stringify(p) === collection) ??
    props.path ??
    paths.find((p) => p[0] === "items") ??
    paths[0];
  const raw = path ? at(value, path) : [value];
  const rows: unknown[] = Array.isArray(raw) ? raw : [];
  const active =
    selected === undefined
      ? (focus?.index ?? 0)
      : rows.findIndex((row, i) => rowId(row, i) === selected);
  const current = rows[active];
  const start = Math.floor(active / SIZE) * SIZE;
  const base = path ? [...path, active] : [];
  const linked = object(current) && Array.isArray(current.sources) && object(current.json);
  const cells = (row: unknown): Data => {
    if (!object(row)) return { value: row };
    return linked && object(row.json) ? row.json : row;
  };
  const page = rows.slice(start, start + SIZE);
  const columns = Array.from(new Set(page.flatMap((row) => Object.keys(cells(row)))));
  function choose(i: number) {
    if (i >= 0 && i < rows.length) select(rowId(rows[i], i));
  }
  function field(keys: Path, val: unknown, name: string) {
    const full = label([source, ...keys]);
    const kind = val === null ? "null" : Array.isArray(val) ? "array" : typeof val;
    const expression = keys.every((k) => typeof k === "string" && /^\w+$/.test(k))
      ? "{{" + full + "}}"
      : "";
    const binding = { node_key: source, port, path: keys, kind, linked, rowIndex: path?.length };
    const target =
      focus?.field &&
      active === focus.index &&
      JSON.stringify(keys) ===
        JSON.stringify([...base, ...(linked ? ["json"] : []), ...focus.field]);
    return (
      <span
        className={cx(
          "inline-flex max-w-full items-center gap-1 font-mono text-xs",
          target && "rounded bg-danger/15 text-danger",
        )}
      >
        <span
          title={full}
          draggable={!!source}
          className={cx("break-all", source && "cursor-grab text-primary")}
          onDragStart={(e) => {
            e.dataTransfer.setData("application/x-workflow-binding", JSON.stringify(binding));
            if (expression) e.dataTransfer.setData("text/plain", expression);
          }}
        >
          {name}
        </span>
        {source ? (
          <button
            type="button"
            className="rounded p-1 text-muted hover:bg-foreground/10"
            aria-label={t("workflows.editor.copyPath") + " " + full}
            title={full}
            onClick={async () => {
              await navigator.clipboard.writeText(JSON.stringify(keys));
              setCopied(full);
            }}
          >
            {copied === full ? t("workflows.editor.copied") : <Copy size={11} />}
          </button>
        ) : null}
        {source && expression ? (
          <button
            type="button"
            title={expression}
            aria-label={t("workflows.editor.interpolate") + " " + full}
            onClick={async () => {
              await navigator.clipboard.writeText(expression);
              setCopied(full);
            }}
          >
            <Braces size={12} />
          </button>
        ) : null}
      </span>
    );
  }
  function tree(row: unknown, keys: Path): React.ReactNode {
    if (!object(row) && !Array.isArray(row))
      return <span className="break-all text-xs">{String(row)}</span>;
    return Object.entries(row).map(([name, val]) => {
      const next = [...keys, Array.isArray(row) ? Number(name) : name];
      const header = (
        <>
          {field(next, val, name)}{" "}
          <small className="text-muted">
            {Array.isArray(val) ? "[" + val.length + "]" : val === null ? "null" : typeof val}
          </small>
        </>
      );
      return (
        <div key={name} className="border-l border-border py-1 pl-2">
          {object(val) || Array.isArray(val) ? (
            <Branch
              header={header}
              initial={
                name !== "sources" &&
                next.length <= base.length + 2 &&
                (!Array.isArray(val) || val.length <= SIZE)
              }
            >
              {() => tree(val, next)}
            </Branch>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-1">
              <span>{header}</span>
              {tree(val, next)}
            </div>
          )}
        </div>
      );
    });
  }
  return (
    <div ref={panel} className="space-y-3">
      <div className="flex rounded-control bg-foreground/5 p-1">
        {(Object.keys(views) as (keyof typeof views)[]).map((key) => {
          const Icon = views[key];
          return (
            <button
              type="button"
              key={key}
              className="flex flex-1 items-center justify-center gap-1 rounded-control px-1 py-1.5 text-xs text-muted aria-pressed:bg-surface aria-pressed:text-foreground aria-pressed:shadow-sm"
              aria-pressed={view === key}
              onClick={() => setView(key)}
            >
              <Icon size={13} />
              {t(`workflows.editor.${key}`)}
            </button>
          );
        })}
      </div>
      {path ? (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          {paths.length > 1 ? (
            <select
              aria-label={t("workflows.editor.array")}
              className="max-w-40 bg-surface"
              value={JSON.stringify(path)}
              onChange={(e) => {
                setCollection(e.target.value);
                select(undefined);
              }}
            >
              {paths.map((p) => (
                <option key={JSON.stringify(p)} value={JSON.stringify(p)}>
                  {label(p)}
                </option>
              ))}
            </select>
          ) : null}
          {field(path, raw, label(path))}
          {rows.length ? (
            <div className="flex items-center gap-2 tabular-nums">
              <button
                type="button"
                aria-label={t("workflows.editor.previous")}
                disabled={active <= 0}
                onClick={() => choose(active - 1)}
              >
                <ChevronLeft size={16} />
              </button>
              <form
                className="flex items-center gap-1"
                onSubmit={(e) => {
                  e.preventDefault();
                  choose(Number(new FormData(e.currentTarget).get("item")) - 1);
                }}
              >
                <input
                  key={active}
                  type="number"
                  min={1}
                  max={rows.length}
                  name="item"
                  aria-label={t("workflows.editor.row")}
                  defaultValue={active + 1}
                  className="w-14 rounded border border-border px-1 py-1"
                  onBlur={(e) => {
                    if (e.target.validity.valid && e.target.value)
                      choose(e.target.valueAsNumber - 1);
                    else e.target.value = String(active + 1);
                  }}
                />{" "}
                / {rows.length}
              </form>
              <button
                type="button"
                aria-label={t("workflows.editor.next")}
                disabled={active >= rows.length - 1}
                onClick={() => choose(active + 1)}
              >
                <ChevronRight size={16} />
              </button>
            </div>
          ) : null}
        </div>
      ) : null}
      {active < 0 || active >= rows.length ? (
        <p role="status">
          {t(
            !rows.length && !focus ? "workflows.editor.emptyList" : "workflows.editor.unavailable",
          )}
        </p>
      ) : (
        <>
          {linked ? (
            <code className="block truncate text-xs text-muted" title={rowId(current, active)}>
              {rowId(current, active)}
            </code>
          ) : null}
          {view === "json" ? (
            <pre className="overflow-auto rounded-control bg-foreground/5 p-3 text-xs">
              {JSON.stringify(current, null, 2)}
            </pre>
          ) : null}
          {view === "schema" ? (
            <>
              {source ? (
                <p className="text-xs text-muted">{t("workflows.editor.dragHint")}</p>
              ) : null}
              {tree(current, base)}
            </>
          ) : null}
          {view === "table" ? (
            <div className="overflow-auto rounded-control border border-border">
              <table className="w-full text-left text-xs">
                <thead className="bg-foreground/5">
                  <tr>
                    <th>#</th>
                    {columns.map((k) => (
                      <th key={k} className="px-2 py-2">
                        {k}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {page.map((item, i) => {
                    const index = start + i;
                    return (
                      <tr
                        key={index}
                        className="border-t border-border aria-selected:bg-primary/10"
                        aria-selected={active === index}
                      >
                        <td>
                          <button
                            type="button"
                            className="px-2 py-2 font-mono text-primary"
                            onClick={() => choose(index)}
                          >
                            {index + 1}
                          </button>
                        </td>
                        {columns.map((k) => (
                          <td key={k} className="max-w-60 truncate px-2">
                            {field(
                              path
                                ? [
                                    ...path,
                                    index,
                                    ...(linked ? ["json"] : []),
                                    ...(object(item) ? [k] : []),
                                  ]
                                : [k],
                              cells(item)[k],
                              JSON.stringify(cells(item)[k]) ?? "—",
                            )}
                          </td>
                        ))}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {rows.length > SIZE ? (
                <div className="flex justify-between p-2 text-xs">
                  <button type="button" disabled={start === 0} onClick={() => choose(start - SIZE)}>
                    {t("workflows.editor.previous")}
                  </button>
                  {start + 1}–{start + page.length}
                  <button
                    type="button"
                    disabled={start + SIZE >= rows.length}
                    onClick={() => choose(start + SIZE)}
                  >
                    {t("workflows.editor.next")}
                  </button>
                </div>
              ) : null}
            </div>
          ) : null}
        </>
      )}
      {path && Object.keys(value).some((key) => key !== path[0]) ? (
        <details>
          <summary className="cursor-pointer text-xs text-muted">
            {t("workflows.editor.fields")}
          </summary>
          {tree(Object.fromEntries(Object.entries(value).filter(([key]) => key !== path[0])), [])}
        </details>
      ) : null}
    </div>
  );
}

function Branch({
  header,
  initial,
  children,
}: {
  header: React.ReactNode;
  initial: boolean;
  children: () => React.ReactNode;
}) {
  const [open, setOpen] = useState(initial);
  return (
    <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="cursor-pointer">{header}</summary>
      {open ? children() : null}
    </details>
  );
}
