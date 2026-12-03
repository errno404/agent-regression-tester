import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./api";

const respond = (status: number, body: unknown) =>
  vi.fn().mockResolvedValue({ ok: status < 400, status, json: () => Promise.resolve(body) });

describe("api", () => {
  afterEach(() => vi.unstubAllGlobals());
  const storage = (token: string | null) => vi.stubGlobal("sessionStorage", { getItem: () => token });

  it("sends the operator token only when one is stored", async () => {
    const fetch = respond(200, []);
    vi.stubGlobal("fetch", fetch);
    storage(null);
    await api("/runs");
    expect(fetch.mock.calls[0][1].headers.Authorization).toBeUndefined();
    storage("abc");
    await api("/runs");
    expect(fetch.mock.calls[1][1].headers.Authorization).toBe("Bearer abc");
  });

  it("surfaces the server's error message", async () => {
    storage(null);
    vi.stubGlobal("fetch", respond(409, { detail: "Another evaluation is already running." }));
    await expect(api("/runs")).rejects.toThrow("already running");
    vi.stubGlobal("fetch", respond(422, { detail: [{ msg: "x" }] }));
    await expect(api("/runs")).rejects.toThrow("(422)");
  });
});
