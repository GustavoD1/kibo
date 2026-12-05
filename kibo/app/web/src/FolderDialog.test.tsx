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
  it("has no picker in a browser", () => {
    render(<FolderDialog onCreated={() => {}} onClose={() => {}} />);
    expect(screen.queryByRole("button", { name: "Elegir…" })).toBeNull();
  });
  it("fills the path from the native picker inside the app and keeps it on cancel", async () => {
    const open = vi.fn().mockResolvedValueOnce("/Users/yo/proyecto").mockResolvedValueOnce(null);
    vi.stubGlobal("__TAURI__", { dialog: { open } });
    render(<FolderDialog onCreated={() => {}} onClose={() => {}} />);
    const input = screen.getByLabelText("Ruta de la carpeta") as HTMLInputElement;
    fireEvent.click(screen.getByRole("button", { name: "Elegir…" }));
    await waitFor(() => expect(input.value).toBe("/Users/yo/proyecto"));
    expect(open).toHaveBeenCalledWith({ directory: true, title: "Elige una carpeta" });
    fireEvent.click(screen.getByRole("button", { name: "Elegir…" }));
    await waitFor(() => expect(open).toHaveBeenCalledTimes(2));
    await new Promise((r) => setTimeout(r)); // let the cancelled pick settle
    expect(input.value).toBe("/Users/yo/proyecto");
  });
});
