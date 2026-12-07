import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import Message from "./Message";
import PlanCard from "./PlanCard";

afterEach(cleanup);
const plan = { title: "Rutina de gimnasio", steps: [
  { title: "Reparto de días", who: "Kibo (local)", status: "done", result: "Lunes **pecho**" },
  { title: "Ejercicios", who: "Kibo (local)", status: "running" },
  { title: "Probarla una semana", who: "Tú", status: "owner" },
  { title: "Tabla final", who: "Kibo (local)", status: "pending" },
] };

it("ticks done steps, shows the running one, and a done step opens to what it gave", () => {
  render(<PlanCard plan={plan} />);
  expect(screen.getByText("1 de 4")).toBeTruthy();
  expect(screen.getByText("Lunes").closest("details")).toBeTruthy();  // its result, inside the done row
  expect(document.querySelector("li[aria-current='step']")!.textContent).toContain("Ejercicios");
  expect(screen.getByText(/te toca a ti/)).toBeTruthy();
});

it("a saved answer keeps its plan above the text", () => {
  render(<Message msg={{ role: "kibo", text: "La rutina final", meta: { plan } }} chatId="c" index={1} />);
  expect(screen.getByRole("region", { name: "Plan: Rutina de gimnasio" })).toBeTruthy();
  expect(screen.getByText("La rutina final")).toBeTruthy();
});
