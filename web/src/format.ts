export const percent = (v: number | null) => (v === null ? "unknown" : `${(v * 100).toFixed(1)}%`);
export const points = (v: number) => `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)} pts`;
export const seconds = (ms: number | null) => (ms === null ? "unknown" : `${(ms / 1000).toFixed(1)} s`);
export const count = (v: number | null) => (v === null ? "unknown" : v.toLocaleString("en-US"));

export const VERDICTS: Record<string, [string, string]> = {
  improvement: ["Improvement", "The whole 95% interval is above zero."],
  meaningful_regression: ["Meaningful regression", "The whole interval is worse than the allowed margin."],
  no_meaningful_regression: ["No meaningful regression",
    "A drop larger than the margin is unlikely, but an improvement is not established."],
  inconclusive: ["Inconclusive", "The evidence does not support a conclusion either way."],
  invalid_comparison: ["Invalid comparison", "These runs cannot support a verdict."],
};
