import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Home from "./Home";
import { emblemOf } from "./Mark";
import ProjectsView, { when, type Project } from "./projects";
import { initial, KiboContext, type State } from "./store";
import TeamView, { missing, teamSentence, type LocalModel, type Team } from "./TeamView";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const project = (p: Partial<Project>): Project => ({ slug: "faro", title: "Faro", status: "active", updated: "2026-01-05", summary: "Web del faro", next: "Probar la lámpara", folder: null, private: true, ...p });
const model = (m: Partial<LocalModel>): LocalModel => ({ key: "pequeno", role: "diario", label: "Qwen 9B", gb: 5.5, downloaded: true, fits: true, missing_gb: 0, loaded: false, note: "", desc: "El de diario", ...m });
const team = (t: Partial<Team> = {}): Team => ({
  free_gb: 8, models: [model({}), model({ key: "bonsai", role: "code", label: "Bonsai 27B", fits: false, missing_gb: 1.3 })], apple: { available: true },
  external: [{ key: "gemini", label: "Gemini", automatic: true, available: true, plan: "", calls_today: 2, tokens_today: 24100 }, { key: "chatgpt", label: "ChatGPT", automatic: false, available: true, plan: "", calls_today: 0, tokens_today: 0 }],
  worker: { key: "opencode", label: "OpenCode", available: false, reason: "No está instalado", model: null }, ...t,
});
const calls: [string, string, any][] = [];
const server = (projects: Project[], t: Team | null = team()) => {
  calls.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (u: string, init?: RequestInit) => {
    calls.push([init?.method ?? "GET", u, init?.body ? JSON.parse(String(init.body)) : null]);
    const body = u === "/api/projects" ? projects : u === "/api/team" ? t : u === "/api/chats" ? { id: "n1", mode: "chat", messages: [], turns: [] } : u.endsWith("/messages") ? { turn: "t1" } : [];
    return new Response(JSON.stringify(body));
  }));
};
const show = (ui: React.ReactNode, s: Partial<State> = {}, dispatch: (a: any) => void = () => {}) =>
  render(<KiboContext.Provider value={{ state: { ...initial, ...s }, dispatch }}>{ui}</KiboContext.Provider>);

describe("Home", () => {
  it("says who can work now and where each project was left", async () => {
    server([project({}), project({ slug: "viejo", title: "Viejo", status: "done" })]);
    show(<Home />, { pendingProposals: 2 });
    expect(await screen.findByText("Probar la lámpara")).toBeTruthy();
    expect(await screen.findByText(/Ahora pueden trabajar Qwen 9B, Apple Intelligence y Gemini\. Le falta memoria a Bonsai 27B \(1,3\sGB\)\./)).toBeTruthy();
    expect(screen.queryByText("Viejo")).toBeNull();
    expect(screen.getByRole("button", { name: "Hay 2 propuestas esperando tu decisión" })).toBeTruthy();
  });
  it("Retomar opens the project's folder and asks where it was left", async () => {
    server([project({ folder: "/tmp/faro" })]);
    const dispatch = vi.fn();
    show(<Home />, {}, dispatch);
    fireEvent.click(await screen.findByRole("button", { name: "Retomar Faro" }));
    await waitFor(() => expect(calls).toContainEqual(["POST", "/api/chats/n1/messages", { text: "¿Por dónde íbamos con Faro?", files: [] }]));
    expect(calls).toContainEqual(["POST", "/api/chats", { mode: "core", folder: "/tmp/faro" }]);
    expect(dispatch).toHaveBeenCalledWith({ type: "mode", mode: "core" });
  });
  it("in Core lists only projects with a folder", async () => {
    server([project({}), project({ slug: "b", title: "Barca", folder: "/tmp/barca" })]);
    show(<Home />, { mode: "core" });
    expect(await screen.findByText("Barca")).toBeTruthy();
    expect(screen.queryByText("Faro")).toBeNull();
  });
  it("does not open a project while Kibo is answering", async () => {
    server([project({})]);
    show(<ProjectsView />, { turn: { id: "t", chat: "a", events: [], running: true } });
    expect((await screen.findByRole("button", { name: "Retomar Faro" }) as HTMLButtonElement).disabled).toBe(true);
  });
  it("survives an older Core without these routes", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response('{"detail":"Not Found"}', { status: 404 })));
    show(<Home />);
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(screen.getByRole("heading", { level: 1 })).toBeTruthy();
  });
});

describe("Team", () => {
  it("writes the state in words and only offers who can answer", async () => {
    server([]);
    show(<TeamView />);
    expect(await screen.findByText(/^Faltan 1,3\sGB$/)).toBeTruthy();
    expect(screen.getByText("2 consultas hoy, 24,1k tokens")).toBeTruthy();
    expect(screen.getByText("No está instalado")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Preguntar a Qwen 9B" })).toBeTruthy();
    for (const n of ["Bonsai 27B", "OpenCode", "ChatGPT"]) expect(screen.queryByRole("button", { name: `Preguntar a ${n}` })).toBeNull();
  });
  it("picking one saves it, and stays here with the reason when it cannot", async () => {
    server([]);
    const dispatch = vi.fn();
    show(<TeamView />, { settings: { model: "auto", speak: false, details: false, web: true } }, dispatch);
    fireEvent.click(await screen.findByRole("button", { name: "Preguntar a Qwen 9B" }));
    await waitFor(() => expect(dispatch).toHaveBeenCalledWith({ type: "mode", mode: "chat" }));
    expect(calls).toContainEqual(["POST", "/api/settings", { model: "pequeno" }]);
    dispatch.mockClear();
    vi.stubGlobal("fetch", vi.fn(async () => new Response('{"detail":"No se puede"}', { status: 400 })));
    fireEvent.click(screen.getByRole("button", { name: "Preguntar a Qwen 9B" }));
    expect((await screen.findByRole("alert")).textContent).toBe("No se puede");
    expect(dispatch).not.toHaveBeenCalledWith({ type: "mode", mode: "chat" });
  });
  it("does not promise OpenCode when its model does not fit", () => {
    const t = team({ worker: { key: "opencode", label: "OpenCode", available: true, reason: "", model: "Bonsai 27B" } });
    expect(teamSentence(t)).not.toContain("OpenCode");
    expect(teamSentence({ ...t, models: [model({ label: "Bonsai 27B" })] })).toContain("OpenCode");
  });
  it("sentences for one and for none", () => {
    const none = team({ models: [], apple: { available: false }, external: [] });
    expect(teamSentence(none)).toBe("Ahora mismo no hay ninguna IA disponible.");
    expect(teamSentence({ ...none, models: [model({})] })).toBe("Ahora puede trabajar Qwen 9B.");
    expect(missing(model({ downloaded: false }))).toBe("Sin descargar");
    expect(teamSentence({ ...none, models: [model({ fits: false, missing_gb: 2 })] })).toBe("Ahora puede trabajar Qwen 9B."); // slower, but it answers
  });
});

it("dates a project in words", () => {
  const now = new Date(2026, 0, 6);
  expect(when(project({}), now)).toBe("ayer");
  expect(when(project({ status: "paused", updated: "2026-01-01" }), now)).toBe("en pausa, hace 5 días");
  expect(when(project({ updated: "" }), now)).toBe("");
});

it("gives each AI its emblem and a generic one to the rest", () => {
  expect(["Kibo", "Ternary Bonsai 27B", "Gemma 4 26B", "Qwen3.5 9B", "Apple Intelligence", "Claude", "Gemini", "OpenCode", "Codex", "ChatGPT", "Otro"].map(emblemOf))
    .toEqual(["head", "pine", "diamonds", "bars", "comma", "fan", "moons", "square", "well", "letter", "eye"]);
});
