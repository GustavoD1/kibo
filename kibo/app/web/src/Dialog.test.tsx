import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import Dialog from "./Dialog";

afterEach(cleanup);

it("with only buttons: focus lands inside, Esc closes, Tab stays inside", () => {
  const onClose = vi.fn();
  render(<Dialog title="Ver" onClose={onClose}><button>Cerrar</button></Dialog>);
  const dlg = screen.getByRole("dialog");
  expect(dlg.contains(document.activeElement)).toBe(true);
  fireEvent.keyDown(document.activeElement!, { key: "Tab" });
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Cerrar" }));
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  expect(onClose).toHaveBeenCalled();
});

it("with nothing focusable: the box takes focus and Tab does not leave", () => {
  render(<Dialog title="Ver" onClose={() => {}}><p>texto</p></Dialog>);
  const dlg = screen.getByRole("dialog");
  expect(document.activeElement).toBe(dlg);
  const ev = new KeyboardEvent("keydown", { key: "Tab", bubbles: true, cancelable: true });
  dlg.dispatchEvent(ev);
  expect(ev.defaultPrevented).toBe(true);
});
