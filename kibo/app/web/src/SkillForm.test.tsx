import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SkillForm from "./SkillForm";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("SkillForm", () => {
  it("has only name, description, instructions and two yes/no questions", () => {
    render(<SkillForm onSaved={() => {}} onCancel={() => {}} />);
    expect(screen.getAllByRole("textbox")).toHaveLength(3);
    expect(screen.getAllByRole("checkbox").map((c) => c.parentElement!.textContent)).toEqual(["Puede buscar en internet", "Puede escribir en tus notas"]);
  });
  it("posts the three texts and the two answers, and shows the server's 400 inline", async () => {
    const f = vi.fn(async () => new Response(JSON.stringify({ detail: "escribe qué debe hacer Kibo" }), { status: 400 }));
    vi.stubGlobal("fetch", f);
    const onSaved = vi.fn();
    render(<SkillForm onSaved={onSaved} onCancel={() => {}} />);
    fireEvent.change(screen.getByRole("textbox", { name: /Nombre/ }), { target: { value: "escudo-sevilla" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Puede buscar en internet" }));
    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => screen.getByRole("alert"));
    expect(screen.getByRole("alert").textContent).toBe("escribe qué debe hacer Kibo");
    expect(onSaved).not.toHaveBeenCalled();
    expect(JSON.parse((f.mock.calls[0] as any)[1].body)).toEqual({ name: "escudo-sevilla", description: "", instructions: "", web: true, write: false });
  });
});
