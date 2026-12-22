import { expect, it } from "vitest";

import { chatAddress } from "./chat-address";

it("addresses a Discord private chat by its user", () => {
  expect(chatAddress("discord", { id: "123", kind: "private", username: "dana" })).toBe("user:123");
  expect(chatAddress("discord", { id: "456", kind: "channel", username: null })).toBe("456");
});

it("keeps Telegram chat ids and public channel names", () => {
  expect(chatAddress("telegram", { id: "123", kind: "private", username: "dana" })).toBe("123");
  expect(chatAddress("telegram", { id: "-100", kind: "channel", username: "news" })).toBe("@news");
});
