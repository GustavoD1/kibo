import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Message from "./Message";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const kibo = { role: "kibo", text: "Hola **mundo**", meta: { model_label: "Qwen 7B", seconds: 9.5, sources: ["wiki/a.md"], urls: ["https://x.org/p"], warnings: ["Cuidado"] } };

describe("Message", () => {
  it("renders markdown, comma decimals, sources and warnings", () => {
    render(<Message msg={kibo} chatId="c" index={1} />);
    expect(screen.getByText("mundo").tagName).toBe("STRONG");
    expect(screen.getByText("Qwen 7B").tagName).toBe("B");
    expect(screen.getByText("9,5 s")).toBeTruthy();
    expect(document.querySelector("[data-emblem=bars]")).toBeTruthy();
    expect(screen.getByText("a")).toBeTruthy();
    expect(screen.getByRole("link", { name: "x.org" })).toBeTruthy();
    expect(screen.getByText("Cuidado").className).toContain("err");
  });
  it("shows the lines that came after the answer, errors in red", () => {
    const m = { ...kibo, meta: { ...kibo.meta, after: [{ type: "ok", text: "Hecho: app.py." }, { type: "error", text: "Falló x" }] } };
    render(<Message msg={m} chatId="c" index={1} />);
    expect(screen.getByText("Hecho: app.py.").className).toContain("after");
    expect(screen.getByText("Hecho: app.py.").className).not.toContain("err");
    expect(screen.getByText("Falló x").className).toContain("err");
  });
  it("the speaker icon reads that answer (by its index); the live answer has none yet", async () => {
    const f = vi.fn().mockResolvedValue(new Response(JSON.stringify({ reading: true })));
    vi.stubGlobal("fetch", f);
    render(<Message msg={kibo} chatId="c" index={3} />);
    fireEvent.click(screen.getByRole("button", { name: "Leer en voz alta" }));
    await waitFor(() => expect(f).toHaveBeenCalled());
    expect(f.mock.calls[0][0]).toBe("/api/chats/c/speak");
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({ index: 3 });
    cleanup();
    render(<Message msg={kibo} chatId="c" index={-1} />);
    expect(screen.queryByRole("button", { name: "Leer en voz alta" })).toBeNull();
  });
  it("Copiar writes the text to the clipboard", () => {
    const writeText = vi.fn();
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(<Message msg={kibo} chatId="c" index={1} />);
    fireEvent.click(screen.getByRole("button", { name: "Copiar" }));
    expect(writeText).toHaveBeenCalledWith("Hola **mundo**");
  });
  it("posts feedback with the message index and shows a refusal in red", async () => {
    const f = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: false, message: "No se pudo" })));
    vi.stubGlobal("fetch", f);
    render(<Message msg={kibo} chatId="c" index={3} />);
    fireEvent.click(screen.getByRole("button", { name: "No me gusta" }));
    fireEvent.change(screen.getByPlaceholderText("¿Qué cambio?"), { target: { value: "más corto" } });
    fireEvent.click(screen.getByText("Enviar"));
    await waitFor(() => expect(screen.getByText("No se pudo").className).toContain("err"));
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({ text: "más corto", sentiment: "mal", index: 3 });
  });
  it("opens links in a new tab and drops images", () => {
    render(<Message msg={{ role: "kibo", text: "[uno](https://a.org) ![x](https://e.org/i.png)" }} chatId="c" index={1} />);
    expect(screen.getByRole("link", { name: "uno" }).getAttribute("target")).toBe("_blank");
    expect(document.querySelector(".md img")).toBeNull();
  });
  it("a document Kibo made in the chat has Descargar, which says the folder it chose", async () => {
    const f = vi.fn().mockResolvedValue(new Response(JSON.stringify({ path: "/Users/x/Downloads/Informe.docx" })));
    vi.stubGlobal("fetch", f);
    render(<Message msg={{ ...kibo, files: ["Informe.docx"] }} chatId="abc" index={1} />);
    fireEvent.click(screen.getByRole("button", { name: "Descargar" }));
    expect(await screen.findByText("Guardado: ~/Downloads/Informe.docx")).toBeTruthy();
    expect(f.mock.calls[0][0]).toBe("/api/chats/abc/files/Informe.docx/download");
  });
});

