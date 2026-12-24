import {
  ArrowLeftRight,
  CandlestickChart,
  ChartLine,
  CircleDot,
  Coins,
  FileText,
  type LucideIcon,
  MessageSquare,
  Newspaper,
} from "lucide-react";

import { resourceDefaults } from "./resource-config";

export type PresetId =
  | "github_issue"
  | "slack_message"
  | "notion_page"
  | "binance_candles"
  | "coingecko_price"
  | "exchange_rates"
  | "x_posts"
  | "quickchart";

export type NodePreset = {
  id: PresetId;
  icon: LucideIcon;
  /** Other words to find it by; its title is searched too. */
  aliases: string[];
  /** The service wants a key, so the step cannot be published before a credential is chosen. */
  needsCredential: boolean;
  settings: () => Record<string, unknown>;
};

/** An HTTP Request step filled in for one service. Texts are in `workflows.presets.items.<id>`. */
function preset(
  id: PresetId,
  icon: LucideIcon,
  aliases: string[],
  needsCredential: boolean,
  request: Record<string, unknown>,
): NodePreset {
  return {
    id,
    icon,
    aliases,
    needsCredential,
    settings: () => ({
      ...structuredClone(resourceDefaults.http_request),
      ...structuredClone(request),
      credential_id: needsCredential ? "" : null,
    }),
  };
}

/** Requests to services many workflows use. To add one, add an entry here and its texts. */
export const PRESETS: readonly NodePreset[] = [
  preset("github_issue", CircleDot, ["git", "bug", "ticket"], true, {
    method: "POST",
    url: "https://api.github.com/repos/OWNER/REPO/issues",
    headers: { Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28" },
    body: { title: "", body: "" },
  }),
  preset("slack_message", MessageSquare, ["chat", "notify"], true, {
    method: "POST",
    url: "https://slack.com/api/chat.postMessage",
    body: { channel: "#general", text: "" },
  }),
  preset("notion_page", FileText, ["note", "document"], true, {
    method: "POST",
    url: "https://api.notion.com/v1/pages",
    headers: { "Notion-Version": "2025-09-03" },
    body: {
      parent: { page_id: "" },
      properties: { title: [{ text: { content: "" } }] },
    },
  }),
  preset("binance_candles", CandlestickChart, ["crypto", "ohlc", "kline", "chart"], false, {
    url: "https://data-api.binance.vision/api/v3/klines",
    query: { symbol: "BTCUSDT", interval: "1h", limit: "24" },
  }),
  preset("coingecko_price", Coins, ["crypto", "bitcoin", "coin"], false, {
    url: "https://api.coingecko.com/api/v3/simple/price",
    query: { ids: "bitcoin", vs_currencies: "usd", include_24hr_change: "true" },
  }),
  preset("exchange_rates", ArrowLeftRight, ["currency", "money", "usd", "vnd"], false, {
    url: "https://open.er-api.com/v6/latest/USD",
  }),
  preset("x_posts", Newspaper, ["twitter", "tweet", "social"], true, {
    url: "https://api.x.com/2/tweets/search/recent",
    query: {
      query: "from:ACCOUNT -is:retweet",
      max_results: "10",
      "tweet.fields": "created_at",
    },
  }),
  preset("quickchart", ChartLine, ["chart", "graph", "image"], false, {
    method: "POST",
    // It draws and stores nothing, so it may run again after a crash and in tests without asking.
    read_only: true,
    url: "https://quickchart.io/chart",
    response: "file",
    filename: "chart.png",
    body: {
      version: "3",
      format: "png",
      width: 800,
      height: 400,
      backgroundColor: "white",
      chart: {
        type: "line",
        data: { labels: ["Mon", "Tue", "Wed"], datasets: [{ label: "Price", data: [1, 3, 2] }] },
      },
    },
  }),
];

export function matchingPresets(query: string, title: (id: PresetId) => string): NodePreset[] {
  const words = query.toLowerCase().trim().split(/\s+/);
  return PRESETS.filter(({ id, aliases }) => {
    const text = [title(id), id, ...aliases, "http"].join(" ").toLowerCase();
    return words.every((word) => text.includes(word));
  });
}
