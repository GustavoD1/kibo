import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useReducer } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SettingsView from "./SettingsView";
import TopBar from "./TopBar";
import App from "./App";
import { formatSize, initial, KiboContext, reduce } from "./store";

const cfg = { model: "auto", speak: false, details: false, web: true };
let version: { installed: string; latest: string | null; newer: boolean; dev: boolean; error: string | null };
let chats: Record<string, { id: string }[]>;
let fail: string[];

function Harness({ children }: { children: React.ReactNode }) {
  const [state, dispatch] = useReducer(reduce, initial);
  return <KiboContext.Provider value={{ state, dispatch }}>{children}</KiboContext.Provider>;
}
const archivedChats: Record<string, { id: string }[]> = { chat: [{ id: "d" }], core: [] };
const list = (u: string) => { const q = new URL(u, "http://x").searchParams; return (q.get("archived") === "1" ? archivedChats : chats)[q.get("mode")!]; };
function setup(extra?: React.ReactNode) {
  const f = vi.fn(async (u: string, init?: RequestInit) => {
    if (u === "/api/settings") return new Response(JSON.stringify(cfg));
    if (u === "/api/models") return new Response("[]");
    if (u === "/api/status") return new Response(JSON.stringify({ version: "0.2.0", dev: version.dev, free_gb: 1, npu: false, loaded: null }));
    if (u === "/api/version") return new Response(JSON.stringify(version));
    if (u === "/api/update") return new Response('{"ok":true,"message":"Listo"}');
    if (u === "/api/chats-usage") return new Response(JSON.stringify({ bytes: 2_500_000, notice_due: false }));
    if (u.startsWith("/api/chats?mode=")) return new Response(JSON.stringify(list(u)));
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
  it("does not query /api/version until the button is pressed", async () => {
    const f = setup();
    await screen.findByText("Instalada: 0.2.0");
    expect(f.mock.calls.some((c) => c[0] === "/api/version")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Buscar actualizaciones" }));
    await waitFor(() => expect(f.mock.calls.filter((c) => c[0] === "/api/version").length).toBe(1));
  });
  it("hides Instalar after a successful install", async () => {
    setup();
    fireEvent.click(await screen.findByRole("button", { name: "Buscar actualizaciones" }));
    fireEvent.click(await screen.findByRole("button", { name: "Instalar" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Instalar" }).pop()!);
    await screen.findByText("Reinicia Kibo para usar la nueva versión.");
    expect(screen.queryByRole("button", { name: "Instalar" })).toBeNull();
  });
  it("formats sizes the same everywhere", () => {
    expect(formatSize(0)).toBe("0 KB");
    expect(formatSize(5_000)).toBe("5 KB");
    expect(formatSize(999_999)).toBe("1000 KB");
    expect(formatSize(3_200_000)).toBe("3,2 MB");
  });
  it("uses the singular for one chat", async () => {
    chats = { chat: [], core: [] }; // the one chat is archived: Borrar todos counts it too
    setup();
    fireEvent.click(await screen.findByRole("button", { name: "Borrar todos" }));
    expect(await screen.findByText("Se borrará tu chat. No se puede deshacer.")).toBeTruthy();
  });
  it("stays on Ajustes and shows the failure after Borrar todos", async () => {
    fail = ["b"];
    setup();
    cleanup();
    vi.stubGlobal("fetch", vi.fn(async (u: string, init?: RequestInit) => {
      if (u === "/api/status") return new Response(JSON.stringify({ version: "0.2.0", dev: false, free_gb: 1, npu: false, loaded: null }));
      if (u === "/api/chats-usage") return new Response('{"bytes":1,"notice_due":false}');
      if (u.startsWith("/api/chats?mode=")) return new Response(JSON.stringify(list(u)));
      if (init?.method === "DELETE") return u.endsWith("/b") ? new Response('{"detail":"no"}', { status: 500 }) : new Response(null, { status: 204 });
      if (u === "/api/settings") return new Response(JSON.stringify(cfg));
      return new Response("[]");
    }));
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: /Ajustes/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Borrar todos" }));
    await screen.findByText(/Se borrarán/);
    fireEvent.click(screen.getAllByRole("button", { name: "Borrar todos" }).pop()!);
    expect(await screen.findByText("No he podido borrar 1 chat.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Ajustes" })).toBeTruthy();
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
  it("dev copy checks for a newer release but updates with git", async () => {
    version = { installed: "0.2.0", latest: "0.3.0", newer: true, dev: true, error: null };
    setup();
    expect(await screen.findByText("Copia de desarrollo: se actualiza con git.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Buscar actualizaciones" }));
    expect(await screen.findByText("Hay una versión nueva: 0.3.0")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Instalar" })).toBeNull();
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
    await screen.findByText("Se borrarán tus 4 chats. No se puede deshacer.");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Cancelar" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Borrar todos" }).pop()!);
    await waitFor(() => expect(f.mock.calls.filter((c) => c[1]?.method === "DELETE").map((c) => c[0]).sort()).toEqual(["/api/chats/a", "/api/chats/b", "/api/chats/c", "/api/chats/d"]));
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
