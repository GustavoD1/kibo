import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SlashMenu from "./SlashMenu";

const cmds = [
  { name: "/plan", desc: "Planear", kind: "command" },
  { name: "/play", desc: "Jugar", kind: "skill" },
  { name: "/ayuda", desc: "Ayuda", kind: "command" },
];
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(cmds), { status: 200 })));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("SlashMenu", () => {
  it("filters, Enter picks, Esc closes", async () => {
    const onPick = vi.fn(), onClose = vi.fn();
    render(<SlashMenu query="/pl" core={false} onPick={onPick} onClose={onClose} onActive={() => {}} />);
    // up to 5 s: with the whole suite in parallel the first render took over the 1 s default (flaky)
    expect(await screen.findByRole("option", { name: /\/plan/ }, { timeout: 5000 })).toBeTruthy();
    expect(screen.queryByRole("option", { name: /ayuda/ })).toBeNull();
    expect(screen.getByText("Habilidad")).toBeTruthy();
    fireEvent.keyDown(document, { key: "Enter" });
    expect(onPick).toHaveBeenCalledWith("/plan");
    fireEvent.keyDown(document, { key: "ArrowDown" });
    fireEvent.keyDown(document, { key: "Enter" });
    expect(onPick).toHaveBeenLastCalledWith("/play");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
});
