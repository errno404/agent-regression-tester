import { describe, expect, it } from "vitest";
import { count, percent, points, seconds, VERDICTS } from "./format";

describe("formatting", () => {
  it("keeps unknown values unknown rather than zero", () => {
    expect(percent(null)).toBe("unknown");
    expect(seconds(null)).toBe("unknown");
    expect(count(null)).toBe("unknown");
    expect(count(0)).toBe("0");
  });
  it("signs differences", () => {
    expect(points(0.125)).toBe("+12.5 pts");
    expect(points(-0.05)).toBe("-5.0 pts");
  });
  it("names every backend verdict", () => {
    expect(Object.keys(VERDICTS)).toHaveLength(5);
  });
});
