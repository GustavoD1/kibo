import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SkillForm from "./SkillForm";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("SkillForm", () => {
  it("shows the server's 400 detail inline when the name is missing", async () => {
    const f = vi.fn(async (url: string, init?: RequestInit) =>
      url === "/api/tools" ? new Response(JSON.stringify([{ name: "search", desc: "buscar" }]))
        : new Response(JSON.stringify({ detail: "herramientas no válidas: ninguna" }), { status: 400 }));
    vi.stubGlobal("fetch", f);
    const onSaved = vi.fn();
    render(<SkillForm onSaved={onSaved} onCancel={() => {}} />);
    await screen.findByRole("checkbox", { name: /search/ });
    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => screen.getByRole("alert"));
    expect(screen.getByRole("alert").textContent).toBe("herramientas no válidas: ninguna");
    expect(onSaved).not.toHaveBeenCalled();
    const post = f.mock.calls.find((c) => c[0] === "/api/skills")!;
    expect(JSON.parse(post[1]!.body as string)).toMatchObject({ name: "", tools: [], steps: [], weight: "routine" });
  });
});
