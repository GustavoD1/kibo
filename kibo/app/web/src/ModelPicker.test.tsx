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
const settings = (model: string) => ({ settings: { model, speak: false, details: false, web: true } });

describe("ModelPicker", () => {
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
