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
});
