import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "./api";

beforeEach(() => {
  sessionStorage.clear();
  history.replaceState(null, "", "/?t=tok123&x=1");
});
afterEach(() => vi.unstubAllGlobals());

const stub = (res: Response) => {
  const f = vi.fn().mockResolvedValue(res);
  vi.stubGlobal("fetch", f);
  return f;
};

describe("api", () => {
  it("sends the bearer token and strips ?t= from the URL", async () => {
    const f = stub(Response.json({ ok: true }));
    expect(await api("/api/status")).toEqual({ ok: true });
    expect(f.mock.calls[0][0]).toBe("/api/status");
    expect(new Headers(f.mock.calls[0][1].headers).get("Authorization")).toBe("Bearer tok123");
    expect(location.search).toBe("?x=1");
    expect(sessionStorage.getItem("kibo.token")).toBe("tok123");
  });

  it("keeps the token after the URL no longer has it", async () => {
    stub(Response.json({}));
    await api("/a");
    history.replaceState(null, "", "/");
    const f = stub(Response.json({}));
    await api("/b");
    expect(new Headers(f.mock.calls[0][1].headers).get("Authorization")).toBe("Bearer tok123");
  });

  it("throws ApiError with the server detail on 409", async () => {
    stub(Response.json({ detail: "Ya hay un turno en curso" }, { status: 409 }));
    const err = (await api("/api/turn", { method: "POST" }).catch((e) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(409);
    expect(err.detail).toBe("Ya hay un turno en curso");
  });
});
