import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import UpdateBanner from "./UpdateBanner";

let version: { installed: string; latest: string | null; newer: boolean; dev: boolean; error: string | null };
let posted: string[];

beforeEach(() => {
  version = { installed: "0.3.0", latest: "0.4.0", newer: true, dev: false, error: null };
  posted = [];
  vi.stubGlobal("fetch", vi.fn(async (u: string, init?: RequestInit) => {
    if (u === "/api/version") return new Response(JSON.stringify(version));
    if (u === "/api/update") { posted.push(String(init?.body)); return new Response('{"ok":true,"message":""}'); }
    return new Response("{}");
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); delete (window as { __TAURI__?: unknown }).__TAURI__; });

it("says nothing when there is no newer version (or it is a development copy)", async () => {
  version = { ...version, newer: false };
  render(<UpdateBanner />);
  await new Promise((r) => setTimeout(r, 20));
  expect(screen.queryByRole("status")).toBeNull();
});

it("in a browser: Actualizar installs Kibo Core of that version and says to reopen Kibo", async () => {
  render(<UpdateBanner />);
  expect(await screen.findByText("Hay una versión nueva de Kibo: 0.4.0.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Actualizar" }));
  expect(await screen.findByText(/Cierra Kibo y vuelve a abrirlo/)).toBeTruthy();
  expect(posted).toEqual(['{"version":"0.4.0"}']);
  expect(screen.queryByRole("button", { name: "Actualizar" })).toBeNull();
});

it("in Kibo.app: the signed app update downloads with progress, then the app relaunches", async () => {
  const relaunch = vi.fn(async () => {});
  (window as { __TAURI__?: unknown }).__TAURI__ = {
    updater: { check: async () => ({ downloadAndInstall: async (f: (e: unknown) => void) => {
      f({ event: "Started", data: { contentLength: 4 } });
      f({ event: "Progress", data: { chunkLength: 2 } });
    } }) },
    process: { relaunch },
  };
  render(<UpdateBanner />);
  fireEvent.click(await screen.findByRole("button", { name: "Actualizar" }));
  await waitFor(() => expect(relaunch).toHaveBeenCalled());
  expect(posted).toEqual([]);
  expect(screen.getByText("Reiniciando…")).toBeTruthy();
});

it("Ahora no hides it", async () => {
  render(<UpdateBanner />);
  fireEvent.click(await screen.findByRole("button", { name: "Ahora no" }));
  expect(screen.queryByRole("status")).toBeNull();
});
