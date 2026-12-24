/** Reads a cURL command into the settings of an HTTP Request step. Nothing is run or sent (spec W10-05). */
import { mayNameHeader } from "./resource-config";

export type CurlRequest = {
  settings: {
    method: string;
    url: string;
    query: Record<string, string>;
    headers: Record<string, string>;
    body: unknown;
  };
  /** Names of what was left out because it is a secret; never the secret itself. */
  secrets: string[];
  /** Parts of the command the step has no place for. */
  skipped: string[];
};

const METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"];
/** Short options as their long names. */
const SHORT: Record<string, string> = {
  X: "request",
  H: "header",
  d: "data",
  G: "get",
  I: "head",
  A: "user-agent",
  e: "referer",
  u: "user",
  b: "cookie",
  F: "form",
  L: "location",
  k: "insecure",
  s: "silent",
  S: "show-error",
  v: "verbose",
  i: "include",
  f: "fail",
  N: "no-buffer",
  g: "globoff",
  "#": "progress-bar",
  o: "output",
  O: "remote-name",
  m: "max-time",
  x: "proxy",
  E: "cert",
  T: "upload-file",
  c: "cookie-jar",
  w: "write-out",
  r: "range",
  K: "config",
};
/** Options that only change what curl prints or how it reads the answer. */
const HARMLESS = new Set(
  "silent show-error verbose include fail no-buffer globoff progress-bar compressed no-progress-meter http1.1 http2".split(
    " ",
  ),
);
const DATA = new Set(["data", "data-raw", "data-binary", "data-ascii", "data-urlencode", "json"]);
/** Known options that take a value and have no place in a step. */
const WITH_VALUE = new Set(
  "form form-string output max-time connect-timeout retry retry-delay proxy proxy-user cert key cacert upload-file cookie-jar write-out range config resolve limit-rate max-redirs interface".split(
    " ",
  ),
);
const SECRET_PARAMETER =
  /^(?:.*[-_])?(?:api[-_]?key|key|token|secret|password|sig|signature|accesstoken)$/i;

type Reading = {
  method?: string;
  url?: string;
  get: boolean;
  headers: [string, string][];
  data: { text: string; json: boolean }[];
  secrets: string[];
  skipped: string[];
};

export function parseCurl(command: string): CurlRequest | null {
  const words = split(command.trim());
  if (words?.shift() !== "curl") return null;
  const read: Reading = { get: false, headers: [], data: [], secrets: [], skipped: [] };
  while (words.length) if (!readWord(read, words)) return null;
  if (!read.url) return null;
  return requestOf(read, read.url);
}

/** Takes the next option with its value, or the address, off `words`. False when a value is missing. */
function readWord(read: Reading, words: string[]): boolean {
  const word = words.shift()!;
  if (word.startsWith("--")) return readOption(read, word.slice(2), word, words);
  if (!word.startsWith("-") || word === "-") {
    read.url ??= word;
    return true;
  }
  // Short options may be joined, the last one with its value: -sSXPOST.
  for (let i = 1; i < word.length; i += 1) {
    const name = SHORT[word[i]!];
    const shown = `-${word[i]}`;
    if (name && takesValue(name)) {
      if (i + 1 < word.length) words.unshift(word.slice(i + 1));
      return readOption(read, name, shown, words);
    }
    if (name) readOption(read, name, shown, words);
    else read.skipped.push(shown);
  }
  return true;
}

function takesValue(name: string): boolean {
  return (
    DATA.has(name) ||
    WITH_VALUE.has(name) ||
    [
      "request",
      "url",
      "header",
      "user-agent",
      "referer",
      "user",
      "cookie",
      "oauth2-bearer",
    ].includes(name)
  );
}

function readOption(read: Reading, name: string, shown: string, words: string[]): boolean {
  if (!takesValue(name)) {
    if (name === "get") read.get = true;
    else if (name === "head") read.skipped.push("HEAD");
    else if (!HARMLESS.has(name)) read.skipped.push(shown);
    return true;
  }
  const value = words.shift();
  if (value === undefined) return false;
  if (DATA.has(name)) readData(read, name, shown, value);
  else if (name === "request") read.method = value.toUpperCase();
  else if (name === "url") read.url = value;
  else if (name === "header") readHeader(read, value);
  else if (name === "user-agent") read.headers.push(["User-Agent", value]);
  else if (name === "referer") read.headers.push(["Referer", value]);
  else if (["user", "cookie", "oauth2-bearer"].includes(name)) read.secrets.push(shown);
  else read.skipped.push(`${shown} ${value}`);
  return true;
}

function readHeader(read: Reading, line: string) {
  const colon = line.indexOf(":");
  const name = (colon < 0 ? line.replace(/;$/, "") : line.slice(0, colon)).trim();
  const value = colon < 0 ? "" : line.slice(colon + 1).trim();
  // The step sets these itself; asking for another encoding could make the answer unreadable.
  if (["content-length", "connection", "accept-encoding"].includes(name.toLowerCase())) return;
  if (mayNameHeader(name)) read.headers.push([name, value]);
  else if (["host", "transfer-encoding", "te", "upgrade", "expect"].includes(name.toLowerCase()))
    read.skipped.push(line);
  else read.secrets.push(name);
}

function readData(read: Reading, name: string, shown: string, value: string) {
  if (value.startsWith("@") && name !== "data-raw") {
    read.skipped.push(`${shown} ${value}`);
    return;
  }
  let text = value;
  if (name === "data-urlencode") {
    // `name=text` encodes the text only.
    const equals = value.indexOf("=");
    text = `${value.slice(0, equals + 1)}${encodeURIComponent(value.slice(equals + 1))}`;
  }
  read.data.push({ text, json: name === "json" });
}

function requestOf(read: Reading, address: string): CurlRequest {
  const { secrets, skipped } = read;
  const data = read.data.map((part) => part.text).join(read.data.some((p) => p.json) ? "" : "&");
  let [url, search] = cut(address.split("#")[0]!, "?");
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(url)) url = `http://${url}`;
  url = url.replace(/^([a-z]+:\/\/)([^/@]*)@/i, (_, scheme: string, person: string) => {
    secrets.push(`${person.split(":")[0]}@${url.slice(url.indexOf("@") + 1).split("/")[0]}`);
    return scheme;
  });
  if (read.get && data) search = [search, data].filter(Boolean).join("&");

  let body: unknown = null;
  if (data && !read.get) {
    body = jsonOf(data);
    if (body === null) skipped.push(`-d ${data}`);
  }
  let method = read.method ?? (data && !read.get ? "POST" : "GET");
  if (!METHODS.includes(method)) {
    skipped.push(method);
    method = body === null ? "GET" : "POST";
  }
  if (method === "GET" && body !== null) {
    skipped.push(`-d ${data}`);
    body = null;
  }
  return {
    settings: {
      method,
      ...addressOf(url, search, secrets),
      headers: Object.fromEntries(read.headers),
      body,
    },
    secrets,
    skipped,
  };
}

/** The query as names and values. One that repeats a name stays in the address: the form holds one value per name. */
function addressOf(url: string, search: string, secrets: string[]) {
  const all = Array.from(new URLSearchParams(search));
  const kept = all.filter(([name]) => {
    const secret = SECRET_PARAMETER.test(name);
    if (secret) secrets.push(name);
    return !secret;
  });
  if (new Set(kept.map(([name]) => name)).size === kept.length)
    return { url, query: Object.fromEntries(kept) };
  const text = kept.length === all.length ? search : new URLSearchParams(kept).toString();
  return { url: `${url}?${text}`, query: {} };
}

/** An object or a list, the only bodies a step sends. */
function jsonOf(text: string): unknown {
  try {
    const value: unknown = JSON.parse(text);
    return typeof value === "object" ? value : null;
  } catch {
    return null;
  }
}

function cut(text: string, at: string): [string, string] {
  const index = text.indexOf(at);
  return index < 0 ? [text, ""] : [text.slice(0, index), text.slice(index + 1)];
}

const ESCAPES: Record<string, string> = { n: "\n", r: "\r", t: "\t" };

/** The words of a shell command. Null when a quote is not closed. */
function split(text: string): string[] | null {
  const words: string[] = [];
  let word: string | null = null;
  let i = 0;
  const until = (quote: string, escape: (next: string) => string | null): boolean => {
    for (i += 1; i < text.length; i += 1) {
      const char = text[i]!;
      if (char === quote) return true;
      const next = char === "\\" ? escape(text[i + 1] ?? "") : null;
      if (next === null) word += char;
      else {
        word += next;
        i += 1;
      }
    }
    return false;
  };
  for (; i < text.length; i += 1) {
    const char = text[i]!;
    if (/\s/.test(char)) {
      if (word !== null) words.push(word);
      word = null;
      continue;
    }
    if (char === "\\") {
      const line = /^\\\r?\n/.exec(text.slice(i));
      if (line) {
        i += line[0].length - 1;
        continue;
      }
      word = (word ?? "") + (text[i + 1] ?? "");
      i += 1;
      continue;
    }
    word ??= "";
    if (char === "'") {
      if (!until("'", () => null)) return null;
    } else if (char === '"') {
      if (
        !until('"', (next) => ('"\\$`'.includes(next) && next ? next : next === "\n" ? "" : null))
      )
        return null;
    } else if (char === "$" && text[i + 1] === "'") {
      i += 1;
      if (!until("'", (next) => (next === "u" ? null : (ESCAPES[next] ?? next)))) return null;
    } else word += char;
  }
  if (word !== null) words.push(word);
  return words;
}
