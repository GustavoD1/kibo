import { act, cleanup, render, screen } from "@testing-library/react";
import { useReducer } from "react";
import { afterEach, describe, expect, it } from "vitest";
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
  const ribbons = () => document.querySelectorAll(".ribbon").length;
  const ans = { type: "answer", text: "Respuesta final", meta: {}, sources: [], urls: [], warnings: [] };

  it("shows one ribbon for several thinkings and none after thinking_end", () => {
    host("c", [{ type: "thinking", text: "a" }, { type: "thinking", text: "b" }]);
    expect(ribbons()).toBe(1);
    cleanup();
    host("c", [{ type: "thinking", text: "a" }, { type: "thinking_end" }]);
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
});
