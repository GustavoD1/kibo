import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import FileTree from "./FileTree";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("FileTree", () => {
  it("marks changed, created and deleted files", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ root: "/p", files: ["app/views.py", "app/new.py", "README.md"] }))));
    render(<FileTree chat="c" refresh={0} changes={["~app/views.py", "+app/new.py", "-old.txt"]} />);
    await waitFor(() => screen.getByText("views.py"));
    expect(screen.getByText("views.py").closest("li")!.dataset.mark).toBe("changed");
    expect(screen.getByText("new.py").closest("li")!.dataset.mark).toBe("created");
    expect(screen.getByText("old.txt").closest("li")!.dataset.mark).toBe("deleted");
    expect(screen.getByText("README.md").closest("li")!.dataset.mark).toBeUndefined();
  });
  it("an undone change loses its mark (2026-12-05: «main.py ~» stayed after Deshacer)", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ root: "/p", files: ["main.py"] }))));
    render(<FileTree chat="c" refresh={0} changes={["~main.py", "+nuevo.py", "=main.py", "=nuevo.py"]} />);
    await waitFor(() => screen.getByText("main.py"));
    expect(screen.getByText("main.py").closest("li")!.dataset.mark).toBeUndefined();
    expect(screen.queryByText("nuevo.py")).toBeNull();
  });
  it("shows the 400 detail when the folder is gone", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "La carpeta ya no existe" }), { status: 400 })));
    render(<FileTree chat="c" refresh={0} changes={[]} />);
    await waitFor(() => screen.getByText("La carpeta ya no existe"));
  });
});
