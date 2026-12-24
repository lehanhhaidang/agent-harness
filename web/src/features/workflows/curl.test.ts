import { expect, it } from "vitest";

import { parseCurl } from "./curl";

it("reads a command as documentation writes it", () => {
  const read = parseCurl(`curl -X POST 'https://api.example.com/v1/orders?dry=1' \\
    --header "Accept: application/json" \\
    -H 'Notion-Version: 2022-06-28' \\
    --data-raw '{"name": "It'\\''s", "tags": ["a", 2]}'`);

  expect(read).toEqual({
    settings: {
      method: "POST",
      url: "https://api.example.com/v1/orders",
      query: { dry: "1" },
      headers: { Accept: "application/json", "Notion-Version": "2022-06-28" },
      body: { name: "It's", tags: ["a", 2] },
    },
    secrets: [],
    skipped: [],
  });
});

it("defaults to GET, and to POST with a body", () => {
  expect(parseCurl("curl https://a.example")?.settings.method).toBe("GET");
  expect(parseCurl(`curl https://a.example -d '{"a":1}'`)?.settings.method).toBe("POST");
  expect(parseCurl(`curl --json '[1]' --url https://a.example`)?.settings).toMatchObject({
    method: "POST",
    body: [1],
  });
});

it("puts -G data in the query", () => {
  expect(
    parseCurl("curl -G https://a.example/s -d q=x --data-urlencode 'w=a b&c'")?.settings,
  ).toEqual({
    method: "GET",
    url: "https://a.example/s",
    query: { q: "x", w: "a b&c" },
    headers: {},
    body: null,
  });
});

it.each([
  [`curl https://a.example -H 'Authorization: Bearer sk-1'`, "Authorization"],
  [`curl https://a.example -H 'X-Api-Key: sk-1'`, "X-Api-Key"],
  ["curl -u ann:sk-1 https://a.example", "-u"],
  ["curl -b 'sid=sk-1' https://a.example", "-b"],
  ["curl https://ann:sk-1@a.example", "ann@a.example"],
  ["curl 'https://a.example?api_key=sk-1&page=2'", "api_key"],
  ["curl 'https://a.example?access_token=sk-1'", "access_token"],
])("keeps the secret of %s out of the step", (command, named) => {
  const read = parseCurl(command);
  expect(read?.secrets).toEqual([named]);
  expect(JSON.stringify(read)).not.toContain("sk-1");
  expect(read?.settings.url).toBe("https://a.example");
});

it("lists what it cannot carry over", () => {
  const read = parseCurl(
    "curl -sSLk --max-time 5 --what -F file=@a.png -o out.json https://a.example",
  );
  expect(read?.skipped).toEqual([
    "-L",
    "-k",
    "--max-time 5",
    "--what",
    "-F file=@a.png",
    "-o out.json",
  ]);
  expect(read?.settings.url).toBe("https://a.example");
  expect(parseCurl("curl -d a=1 -d b=2 https://a.example")?.skipped).toEqual(["-d a=1&b=2"]);
  expect(parseCurl("curl -d @body.json https://a.example")?.skipped).toEqual(["-d @body.json"]);
  expect(parseCurl("curl -I https://a.example")?.skipped).toEqual(["HEAD"]);
});

it("understands joined short options and ignores what only changes the output", () => {
  const read = parseCurl(`curl -sSvXPUT --compressed https://a.example -d'{"a":1}'`);
  expect(read?.settings).toMatchObject({ method: "PUT", body: { a: 1 } });
  expect(read?.skipped).toEqual([]);
});

it("keeps variables, repeated parameters, and escapes", () => {
  expect(parseCurl("curl 'https://a.example/{{x.id}}?q={{ x.q }}'")?.settings).toMatchObject({
    url: "https://a.example/{{x.id}}",
    query: { q: "{{ x.q }}" },
  });
  expect(parseCurl("curl 'https://a.example?id=1&id=2'")?.settings).toMatchObject({
    url: "https://a.example?id=1&id=2",
    query: {},
  });
  expect(
    parseCurl(`curl https://a.example --data-binary $'{"a":"x\\ny\\u0021"}'`)?.settings.body,
  ).toEqual(null);
  expect(parseCurl(`curl https://a.example -d $'{"a":"it\\'s"}'`)?.settings.body).toEqual({
    a: "it's",
  });
});

it("leaves out headers the connection sets itself", () => {
  const read = parseCurl(
    "curl https://a.example -H 'Host: b' -H 'Content-Length: 3' -H 'Accept-Encoding: br' -A me",
  );
  expect(read?.settings.headers).toEqual({ "User-Agent": "me" });
  expect(read?.skipped).toEqual(["Host: b"]);
});

it.each(["", "wget https://a.example", "curl", "curl -X POST", "curl 'https://a.example"])(
  "does not guess at %j",
  (text) => {
    expect(parseCurl(text)).toBeNull();
  },
);
