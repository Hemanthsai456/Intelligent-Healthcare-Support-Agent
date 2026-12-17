import { documentTypeLabel, humanize } from "./format";

describe("documentTypeLabel", () => {
  it("spells out the prior authorization abbreviation", () => {
    expect(documentTypeLabel("PA_REQUEST_FORM")).toBe("Prior authorization request form");
  });

  it("reads other types like humanize", () => {
    expect(documentTypeLabel("REFERRAL_LETTER")).toBe("Referral letter");
    expect(documentTypeLabel("REFERRAL_LETTER")).toBe(humanize("REFERRAL_LETTER"));
  });
});
