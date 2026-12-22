import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useReducer } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import LiveTurn from "./LiveTurn";
import { initial, KiboContext, reduce, type Action } from "./store";

afterEach(cleanup);

describe("LiveTurn", () => {
  it("question cancelled on stop", () => {
    let send: (a: Action) => void = () => {};
    function Host() {
      const [state, dispatch] = useReducer(reduce, initial);
      send = (a) => act(() => dispatch(a));
      return <KiboContext.Provider value={{ state, dispatch }}><LiveTurn chatId="c" />{state.turn.running ? "busy" : "libre"}</KiboContext.Provider>;
    }
    render(<Host />);
    const ev = (event: any) => send({ type: "event", event: { turn: "t", ...event } });
    send({ type: "turn", id: "t" });
    ev({ seq: 1, type: "question", id: "q", text: "¿Seguro?", default: "n", options: [{ key: "s", label: "Sí" }] });
    expect(screen.getByText("¿Seguro?")).toBeTruthy();
    ev({ seq: 2, type: "done", stopped: true });
    expect(screen.queryByText("¿Seguro?")).toBeNull();
    expect(screen.getByText("libre")).toBeTruthy(); // composer (T6) enables on !running
  });

  const host = (chatId = "c", events: any[] = [], running = true, chat: string | null = "c") =>
    render(
      <KiboContext.Provider value={{ state: { ...initial, turn: { id: "t", chat, events: events.map((e, i) => ({ seq: i + 1, turn: "t", ...e })), running } }, dispatch: () => {} }}>
        <LiveTurn chatId={chatId} />
      </KiboContext.Provider>,
    );
  const ribbons = () => document.querySelectorAll(".now").length;
  const ans = { type: "answer", text: "Respuesta final", meta: {}, sources: [], urls: [], warnings: [] };

  it("says what it is doing until the answer starts, then writes it live and without note paths", () => {
    host("c", [{ type: "thinking", text: "a" }, { type: "thinking", text: "b" }]);
    expect(ribbons()).toBe(1);
    expect(screen.getByRole("status").textContent).toBe("b");
    cleanup();
    host("c", [{ type: "thinking", text: "a" }, { type: "thinking_end" }]);
    expect(screen.getByRole("status").textContent).toBe("Pensando…"); // still at it: never a silent screen
    cleanup();
    host("c", [{ type: "thinking", text: "a" }, { type: "partial", text: "Vas por el riego [[wiki/projects/hue" }]);
    expect(ribbons()).toBe(0);
    expect(screen.getByText("Vas por el riego")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Copiar" })).toBeNull();
    cleanup();
    host("c", [{ type: "partial", text: "Respuesta fi" }, ans]);
    expect(screen.queryByText("Respuesta fi")).toBeNull();
    expect(screen.getByText("Respuesta final")).toBeTruthy();
    cleanup();
    host("c", [ans, { type: "ok", text: "Hecho: f.py" }]);
    expect(ribbons()).toBe(0); // it has answered: what follows is not «Pensando…»
  });
  it("a screen reader hears the answer whole, not word by word", () => {
    host("c", [{ type: "partial", text: "Respuesta fi" }]);
    expect(screen.getByText("Respuesta fi").closest("[aria-live]")!.getAttribute("aria-live")).toBe("off");
    cleanup();
    host("c", [ans]);
    expect(screen.getByText("Respuesta final").closest("[aria-live]")!.getAttribute("aria-live")).toBe("polite");
  });
  it("a dictation is not «Pensando…»", () => {
    host("c", [{ type: "voice_level", level: 0.5, spoke: true }, { type: "thinking", text: "Transcribiendo…" }]);
    expect(ribbons()).toBe(0);
  });
  it("keeps the answer after done, without feedback buttons", () => {
    host("c", [ans, { type: "done", stopped: false }], false);
    expect(screen.getByText("Respuesta final")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Me gusta" })).toBeNull();
  });
  it("renders nothing in another chat", () => {
    host("otro", [{ type: "say", text: "hola" }], true, "c");
    expect(screen.queryByText("hola")).toBeNull();
  });

  const ev = (seq: number, e: any) => ({ seq, turn: "t", ...e });
  const diff = { type: "panel", kind: "diff", title: "f.py", body: "+a", subtitle: "" };
  const q = (id: string, text: string) => ({ type: "question", id, text, default: "n", options: [{ key: "s", label: "Sí" }, { key: "n", label: "No" }] });
  const cards = () => document.querySelectorAll(".diffcard").length;

  it("pairs a diff with a question after thinking, not with a later one", () => {
    host("c", [diff, { type: "thinking", text: "x" }, q("q1", "¿Aplico?")]);
    expect(cards()).toBe(1);
    expect(screen.queryByText("¿Aplico?")).toBeNull();
    expect(screen.getByText("Aplicar")).toBeTruthy();
  });
  it("panel, panel, question pairs only the second", () => {
    host("c", [diff, { ...diff, title: "g.py" }, q("q1", "¿Aplico?")]);
    expect(cards()).toBe(2);
    expect(screen.getAllByText("Aplicar").length).toBe(1);
  });
  it("a lone diff panel stays unpaired", () => {
    host("c", [diff]);
    expect(cards()).toBe(1);
    expect(screen.queryByText("Aplicar")).toBeNull();
  });
  it("after «Aplicar todos» an unrelated question stays a normal card", () => {
    const f = vi.fn().mockResolvedValue(new Response("{}")); vi.stubGlobal("fetch", f);
    const t = { type: "question", id: "q1", text: "¿Aplico?", default: "n", options: [{ key: "s", label: "Sí" }, { key: "n", label: "No" }, { key: "t", label: "Sí a todos" }] };
    host("c", [diff, t]);
    fireEvent.click(screen.getByText("Aplicar todos"));
    cleanup();
    // same turn, remount keeps nothing: drive it with a live reducer instead
    let send: (a: Action) => void = () => {};
    function Host() {
      const [state, dispatch] = useReducer(reduce, initial);
      send = (a) => act(() => dispatch(a));
      return <KiboContext.Provider value={{ state, dispatch }}><LiveTurn chatId="c" /></KiboContext.Provider>;
    }
    render(<Host />);
    send({ type: "turn", id: "t", chat: "c" });
    send({ type: "event", event: ev(1, diff) }); send({ type: "event", event: ev(2, t) });
    fireEvent.click(screen.getByText("Aplicar todos"));
    send({ type: "event", event: ev(3, { ...diff, title: "g.py" }) });
    send({ type: "event", event: ev(4, q("q2", "¿Otra cosa?")) });
    expect(screen.getByText("¿Otra cosa?")).toBeTruthy();
    expect(screen.getByText("Sí")).toBeTruthy();
    expect(screen.getByText("Aplicado todos")).toBeTruthy();
  });
  it("switching chat mid-turn does not break hooks", () => {
    const state = { ...initial, turn: { id: "t", chat: "c", events: [], running: true } };
    const ui = (id: string) => <KiboContext.Provider value={{ state, dispatch: () => {} }}><LiveTurn chatId={id} /></KiboContext.Provider>;
    const { rerender } = render(ui("c"));
    expect(() => rerender(ui("other"))).not.toThrow();
  });
});
