import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useReducer } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SettingsView from "./SettingsView";
import TopBar from "./TopBar";
import { initial, KiboContext, reduce } from "./store";

const cfg = { model: "auto", speak: false, details: false, web: true };
let version: object;
let chats: Record<string, { id: string }[]>;
let fail: string[];

function Harness({ children }: { children: React.ReactNode }) {
  const [state, dispatch] = useReducer(reduce, initial);
  return <KiboContext.Provider value={{ state, dispatch }}>{children}</KiboContext.Provider>;
}
function setup(extra?: React.ReactNode) {
  const f = vi.fn(async (u: string, init?: RequestInit) => {
    if (u === "/api/settings") return new Response(JSON.stringify(cfg));
    if (u === "/api/models") return new Response("[]");
    if (u === "/api/version") return new Response(JSON.stringify(version));
    if (u === "/api/update") return new Response('{"ok":true,"message":"Listo"}');
    if (u === "/api/chats-usage") return new Response(JSON.stringify({ bytes: 2_500_000, notice_due: false }));
    if (u.startsWith("/api/chats?mode=")) return new Response(JSON.stringify(chats[u.split("=")[1]]));
    if (init?.method === "DELETE") return fail.some((id) => u.endsWith(id)) ? new Response('{"detail":"no"}', { status: 500 }) : new Response(null, { status: 204 });
    return new Response("{}");
  });
  vi.stubGlobal("fetch", f);
  render(<Harness>{extra}<SettingsView /></Harness>);
  return f;
}

beforeEach(() => {
  localStorage.clear();
  version = { installed: "0.2.0", latest: "0.3.0", newer: true, dev: false, error: null };
  chats = { chat: [{ id: "a" }, { id: "b" }], core: [{ id: "c" }] };
  fail = [];
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("SettingsView", () => {
  it("Claro applies and persists the theme", () => {
    setup();
    fireEvent.click(screen.getByRole("radio", { name: "Claro" }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("kibo.appearance")).toBe("light");
  });
  it("offers the new version and posts /update after confirming", async () => {
    const f = setup();
    fireEvent.click(await screen.findByRole("button", { name: "Buscar actualizaciones" }));
    expect(await screen.findByText("Hay una versión nueva: 0.3.0")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Instalar" }));
    await screen.findByText("Se instalará Kibo 0.3.0. Al terminar, reinicia Kibo.");
    fireEvent.click(screen.getAllByRole("button", { name: "Instalar" }).pop()!);
    expect(await screen.findByText("Listo")).toBeTruthy();
    const c = f.mock.calls.find((c) => c[0] === "/api/update")!;
    expect(JSON.parse(c[1]!.body as string)).toEqual({ version: "0.3.0" });
  });
  it("says so when up to date", async () => {
    version = { installed: "0.3.0", latest: "0.3.0", newer: false, dev: false, error: null };
    setup();
    fireEvent.click(await screen.findByRole("button", { name: "Buscar actualizaciones" }));
    expect(await screen.findByText("Tienes la última versión.")).toBeTruthy();
  });
  it("dev copy has no update button", async () => {
    version = { installed: "0.2.0", latest: null, newer: false, dev: true, error: null };
    setup();
    expect(await screen.findByText("Copia de desarrollo: se actualiza con git.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Buscar actualizaciones" })).toBeNull();
  });
  it("the web switch saves and stays in sync with the top bar", async () => {
    const f = setup(<TopBar />);
    const sw = await screen.findByRole("switch", { name: "Buscar en internet cuando haga falta" });
    expect(sw.getAttribute("aria-checked")).toBe("true");
    const speak = screen.getByRole("button", { name: "Leer en voz alta" });
    fireEvent.click(await screen.findByRole("switch", { name: "Leer en voz alta" }));
    await waitFor(() => expect(speak.getAttribute("aria-pressed")).toBe("true"));
    fireEvent.click(sw);
    expect(sw.getAttribute("aria-checked")).toBe("false");
    const c = f.mock.calls.filter((c) => c[0] === "/api/settings" && c[1]?.method === "POST");
    expect(JSON.parse(c[1][1]!.body as string)).toEqual({ web: false });
  });
  it("Borrar todos confirms, deletes both modes and refreshes", async () => {
    const f = setup();
    fireEvent.click(await screen.findByRole("button", { name: "Borrar todos" }));
    await screen.findByText("Se borrarán tus 3 chats. No se puede deshacer.");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Cancelar" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Borrar todos" }).pop()!);
    await waitFor(() => expect(f.mock.calls.filter((c) => c[1]?.method === "DELETE").map((c) => c[0]).sort()).toEqual(["/api/chats/a", "/api/chats/b", "/api/chats/c"]));
    await waitFor(() => expect(f.mock.calls.filter((c) => c[0] === "/api/chats-usage").length).toBeGreaterThan(1));
    expect(f.mock.calls.filter((c) => String(c[0]).startsWith("/api/chats?mode=")).length).toBeGreaterThanOrEqual(4);
  });
  it("reports chats it could not delete", async () => {
    fail = ["b", "c"];
    setup();
    fireEvent.click(await screen.findByRole("button", { name: "Borrar todos" }));
    await screen.findByText(/Se borrarán/);
    fireEvent.click(screen.getAllByRole("button", { name: "Borrar todos" }).pop()!);
    expect(await screen.findByText("No he podido borrar 2 chats.")).toBeTruthy();
  });
});
