import { describe, expect, it } from "vitest";

import { apiErrorCode, VALIDATION_ERROR } from "./api-error";

describe("apiErrorCode", () => {
  it("reads the code of an application error", () => {
    expect(apiErrorCode({ code: "email_taken", message: "Taken." })).toBe("email_taken");
  });

  it("names request validation errors", () => {
    expect(apiErrorCode({ detail: [{ loc: ["body", "email"], msg: "bad" }] })).toBe(
      VALIDATION_ERROR,
    );
  });

  it("returns undefined for anything else", () => {
    expect(apiErrorCode(new TypeError("Failed to fetch"))).toBeUndefined();
    expect(apiErrorCode("Internal Server Error")).toBeUndefined();
  });
});
