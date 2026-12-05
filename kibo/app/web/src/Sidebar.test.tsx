import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import Sidebar from "./Sidebar";
import { initial, KiboContext, type State } from "./store";

afterEach(cleanup);

const show = (s: Partial<State>) =>
  render(<KiboContext.Provider value={{ state: { ...initial, ...s }, dispatch: () => {} }}><Sidebar /></KiboContext.Provider>);
const now = Date.now() / 1000;

describe("Sidebar", () => {
  it("marks the active chat and shows the proposals count", () => {
    const chat = { id: "a", title: "Receta", updated: now, folder: null };
    show({
      chats: { chat: [chat, { ...chat, id: "b", title: "Otro" }], core: [] },
      currentChat: { ...chat, mode: "chat", messages: [], turns: [] },
      pendingProposals: 3, usageBytes: 3.2e6,
    });
    expect(screen.getByRole("button", { name: "Receta" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("button", { name: "Otro" }).getAttribute("aria-current")).toBeNull();
    expect(screen.getByText("3")).toBeTruthy();
    expect(screen.getByText("Chats: 3,2 MB")).toBeTruthy();
  });
  it("offers a folder session in core", () => {
    show({ mode: "core" });
    expect(screen.getByText("Nueva sesión en carpeta…")).toBeTruthy();
  });
});
