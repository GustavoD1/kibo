import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ModelPicker from "./ModelPicker";
import { initial, KiboContext, type State } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const MODELS = [{ key: "auto", label: "Auto" }, { key: "bonsai", label: "Bonsai 27B" }, { key: "opencode", label: "OpenCode", folder_only: true }];
const show = (s: Partial<State>) => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(MODELS))));
  return render(<KiboContext.Provider value={{ state: { ...initial, ...s }, dispatch: () => {} }}><ModelPicker /></KiboContext.Provider>);
};
const status = (loaded: unknown) => ({ status: { version: "1", free_gb: 13.1, npu: false, dev: false, loaded } as never });
const settings = (model: string) => ({ settings: { model, speak: false, details: false, web: true } });

describe("ModelPicker", () => {
  it("says what is loaded and the memory left", () => {
    show(status({ model: "mlx-community/Qwen3.5-9B-4bit", label: "Qwen3.5 9B" }));
    expect(screen.getByText("Qwen3.5 9B cargado, 13,1 GB libres")).toBeTruthy();
  });
  it.each([{ pid: 1, model: 3 }, { pid: 1 }])("copes with a loaded model without a usable name: %o", (loaded) => {
    show(status(loaded));
    expect(screen.getByText("13,1 GB libres")).toBeTruthy();
  });
  it("offers OpenCode only in Core, and falls back to Kibo's choice outside it", async () => {
    show(settings("opencode"));
    await screen.findByRole("option", { name: "Bonsai 27B" });
    expect(screen.queryByRole("option", { name: "OpenCode" })).toBeNull();
    expect((screen.getByLabelText("Modelo") as HTMLSelectElement).value).toBe("auto");
    cleanup();
    show({ ...settings("opencode"), mode: "core" });
    await screen.findByRole("option", { name: "OpenCode" });
    expect((screen.getByLabelText("Modelo") as HTMLSelectElement).value).toBe("opencode");
  });
});
