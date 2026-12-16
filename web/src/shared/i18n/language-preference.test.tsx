// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import { useTranslation } from "react-i18next";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { I18nProvider } from "./i18n-provider";
import {
  LANGUAGE_STORAGE_KEY,
  readStoredLanguage,
  setLanguagePreference,
} from "./language-preference";

function SampleLabel() {
  const { t } = useTranslation();
  return <span>{t("nav.members")}</span>;
}

beforeEach(() => {
  window.localStorage.clear();
  document.documentElement.lang = "en";
});

afterEach(cleanup);

describe("language preference", () => {
  it("falls back to en for missing or unknown values and persists valid languages", () => {
    expect(readStoredLanguage()).toBe("en");

    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, "fr");
    expect(readStoredLanguage()).toBe("en");

    setLanguagePreference("vi");
    expect(readStoredLanguage()).toBe("vi");
    expect(document.documentElement.lang).toBe("vi");
  });

  it("switches active translations in I18nProvider when the stored language changes", () => {
    render(
      <I18nProvider language="en">
        <SampleLabel />
      </I18nProvider>,
    );

    expect(screen.getByText("Members")).toBeTruthy();

    act(() => {
      setLanguagePreference("vi");
    });

    expect(screen.getByText("Thành viên")).toBeTruthy();
    expect(document.documentElement.lang).toBe("vi");
  });
});
