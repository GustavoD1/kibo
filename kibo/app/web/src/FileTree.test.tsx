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
  it("shows the 400 detail when the folder is gone", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "La carpeta ya no existe" }), { status: 400 })));
    render(<FileTree chat="c" refresh={0} changes={[]} />);
    await waitFor(() => screen.getByText("La carpeta ya no existe"));
  });
});
