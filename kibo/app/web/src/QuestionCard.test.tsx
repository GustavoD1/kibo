import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import QuestionCard from "./QuestionCard";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const body = (f: ReturnType<typeof vi.fn>) => JSON.parse(f.mock.calls[0][1].body);
const ok = () => vi.fn().mockResolvedValue(new Response("{}"));

describe("QuestionCard", () => {
  it("posts the key of the chosen option", () => {
    const f = ok(); vi.stubGlobal("fetch", f);
    render(<QuestionCard q={{ id: "q1", text: "¿Seguimos?", default: "s", options: [{ key: "s", label: "Sí" }, { key: "n", label: "No" }] }} />);
    fireEvent.click(screen.getByText("No"));
    expect(f.mock.calls[0][0]).toBe("/api/answer");
    expect(body(f)).toEqual({ id: "q1", value: "n" });
  });
  it("shows a text field when options is null", () => {
    const f = ok(); vi.stubGlobal("fetch", f);
    render(<QuestionCard q={{ id: "q2", text: "¿Nombre?", default: "", options: null }} />);
    fireEvent.change(screen.getByLabelText("Tu respuesta"), { target: { value: "Ana" } });
    fireEvent.click(screen.getByText("Enviar"));
    expect(body(f)).toEqual({ id: "q2", value: "Ana" });
  });
});
