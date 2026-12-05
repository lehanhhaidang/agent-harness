// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { Breadcrumbs } from "./breadcrumb";

afterEach(cleanup);

describe("Breadcrumbs", () => {
  it("renders back link, ancestor links, and aria-current=page on the last item", () => {
    render(
      <Breadcrumbs
        ariaLabel="Breadcrumb"
        backHref="/apps"
        backLabel="All apps"
        items={[
          { label: "Apps", href: "/apps" },
          { label: "Support Bot", href: "/apps/1" },
          { label: "VIP", href: "/apps/1/roles/2" },
        ]}
      />,
    );

    const back = screen.getByRole("link", { name: "All apps" });
    expect(back.getAttribute("href")).toBe("/apps");

    const nav = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(nav).toBeDefined();

    const appsLink = screen.getByRole("link", { name: "Apps" });
    expect(appsLink.getAttribute("href")).toBe("/apps");

    const appLink = screen.getByRole("link", { name: "Support Bot" });
    expect(appLink.getAttribute("href")).toBe("/apps/1");

    // The final item is the current page even if an href was passed.
    expect(screen.queryByRole("link", { name: "VIP" })).toBeNull();
    expect(screen.getByText("VIP").getAttribute("aria-current")).toBe("page");
  });
});
