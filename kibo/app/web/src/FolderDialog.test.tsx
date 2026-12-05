import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import FolderDialog from "./FolderDialog";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("FolderDialog", () => {
  it("is a modal dialog, shows the 400 detail and closes on Esc", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "No existe esa carpeta" }), { status: 400 })));
    const onClose = vi.fn();
    render(<FolderDialog onCreated={() => {}} onClose={onClose} />);
    expect(screen.getByRole("dialog").getAttribute("aria-modal")).toBe("true");
    fireEvent.change(screen.getByLabelText("Ruta de la carpeta"), { target: { value: "/nada" } });
    fireEvent.click(screen.getByRole("button", { name: "Crear sesión" }));
    await waitFor(() => screen.getByText("No existe esa carpeta"));
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
  it("returns the created chat", async () => {
    const chat = { id: "c1", mode: "core", folder: "/p", title: "p", updated: 1, messages: [], turns: [] };
    const f = vi.fn(async () => new Response(JSON.stringify(chat)));
    vi.stubGlobal("fetch", f);
    const onCreated = vi.fn();
    render(<FolderDialog onCreated={onCreated} onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText("Ruta de la carpeta"), { target: { value: "/p" } });
    fireEvent.click(screen.getByRole("button", { name: "Crear sesión" }));
    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(chat));
    expect(JSON.parse((f.mock.calls[0] as any)[1].body)).toEqual({ mode: "core", folder: "/p" });
  });
});
