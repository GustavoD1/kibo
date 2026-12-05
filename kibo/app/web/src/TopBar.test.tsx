import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import TopBar from "./TopBar";
import { initial, KiboContext } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("TopBar", () => {
  it("shows the loaded model label", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("[]")));
    const status = { version: "1", free_gb: 13.1, npu: false, dev: false, loaded: { model: "mlx-community/Qwen3.5-9B-4bit", label: "Qwen3.5 9B" } };
    render(<KiboContext.Provider value={{ state: { ...initial, status }, dispatch: () => {} }}><TopBar /></KiboContext.Provider>);
    expect(screen.getByText("● Qwen3.5 9B cargado")).toBeTruthy();
  });
});
