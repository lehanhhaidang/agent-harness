// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { ChatMarkdown } from "./chat-markdown";

afterEach(cleanup);

describe("ChatMarkdown", () => {
  it("renders headings, bold text, lists, code blocks, and GFM tables", () => {
    const sample = [
      "### Hướng dẫn nhanh",
      "",
      "Chọn **Khách ẩn danh** và nhập `http://localhost:3000`:",
      "",
      "- Bước 1",
      "- Bước 2",
      "",
      "```bash",
      "docker compose up -d",
      "```",
      "",
      "| Cột A | Cột B |",
      "| --- | --- |",
      "| 1 | 2 |",
    ].join("\n");

    render(<ChatMarkdown content={sample} />);

    expect(screen.getByRole("heading", { name: "Hướng dẫn nhanh", level: 3 })).toBeTruthy();
    expect(screen.getByText("Khách ẩn danh").tagName).toBe("STRONG");
    expect(screen.getByText("http://localhost:3000").tagName).toBe("CODE");
    expect(screen.getByText("Bước 1").closest("li")).toBeTruthy();
    expect(screen.getByText("docker compose up -d").closest("pre")).toBeTruthy();
    expect(screen.getByRole("table")).toBeTruthy();
  });

  it("opens safe links in a new tab, strips javascript: URLs, and escapes raw HTML", () => {
    const untrusted = [
      "[Tài liệu](https://example.com/docs)",
      "[Độc hại](javascript:alert(1))",
      "<script>window.__hacked = true</script>",
    ].join("\n\n");

    const { container } = render(<ChatMarkdown content={untrusted} />);

    const safeLink = screen.getByRole("link", { name: "Tài liệu" });
    expect(safeLink.getAttribute("href")).toBe("https://example.com/docs");
    expect(safeLink.getAttribute("target")).toBe("_blank");
    expect(safeLink.getAttribute("rel")).toBe("noopener noreferrer");

    const badLink = screen.getByText("Độc hại").closest("a");
    expect(badLink?.getAttribute("href") ?? "").toBe("");
    expect(container.querySelector("script")).toBeNull();
  });

  it("never auto-loads images and shows them as links instead", () => {
    const { container } = render(
      <ChatMarkdown
        content={"![Sơ đồ](https://evil.example/pixel?q=secret)\n\n![](javascript:alert(1))"}
      />,
    );

    expect(container.querySelector("img")).toBeNull();
    const link = screen.getByRole("link", { name: "Sơ đồ" });
    expect(link.getAttribute("href")).toBe("https://evil.example/pixel?q=secret");
    expect(container.querySelectorAll("a")).toHaveLength(1);
  });
});
