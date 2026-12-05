import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import DiffCard from "./DiffCard";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const panel = { title: "app/views.py", subtitle: "", body: "--- a\n+++ b\n-viejo\n+nuevo\n igual" };
const q = { id: "q1", text: "¿Aplico este cambio?", default: "n", options: [{ key: "s", label: "Sí" }, { key: "n", label: "No" }, { key: "t", label: "Sí a todos" }] };

describe("DiffCard", () => {
  it("relabels the three options and posts s for Aplicar", () => {
    const f = vi.fn().mockResolvedValue(new Response("{}")); vi.stubGlobal("fetch", f);
    render(<DiffCard panel={panel} q={q} />);
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["Aplicar", "Rechazar", "Aplicar todos"]);
    fireEvent.click(screen.getByRole("button", { name: "Aplicar" }));
    expect(f.mock.calls[0][0]).toBe("/api/answer");
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({ id: "q1", value: "s" });
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("Aplicado")).toBeTruthy();
  });
  it("marks added and removed lines", () => {
    render(<DiffCard panel={panel} q={null} applied />);
    expect(document.querySelectorAll(".dl.add").length).toBe(1);
    expect(document.querySelectorAll(".dl.del").length).toBe(1);
    expect(screen.getByText("Aplicado")).toBeTruthy();
  });
  it("a new document shows its summary and keeps the text behind Ver vista previa", () => {
    render(<DiffCard panel={{ title: "✎ nuevo Informe.docx", subtitle: "Documento nuevo · 7 palabras", body: "+Título\n+Una frase" }} q={q} />);
    expect(screen.getByText("Documento nuevo · 7 palabras")).toBeTruthy();
    const d = document.querySelector("details")!;
    expect(d.open).toBe(false);
    expect(d.querySelector("summary")!.textContent).toBe("Ver vista previa");
  });
});
