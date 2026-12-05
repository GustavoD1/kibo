// The shell's own start-up page (app/ui/index.html) is plain HTML + JS with no build; it is tested here because this
// is where the repo's JS test runner lives. window.__TAURI__ is faked: the commands only record what they were asked.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "vitest";

const page = readFileSync(resolve(process.cwd(), "../../../app/ui/index.html"), "utf8"); // npm test runs in kibo/app/web

async function until(cond: () => boolean) {
  for (let i = 0; i < 400 && !cond(); i++) await new Promise((r) => setTimeout(r, 5));
  expect(cond()).toBe(true);
}

const visible = () => [...document.querySelectorAll("section")].filter((s) => !s.hidden).map((s) => s.id);
const el = (id: string) => document.getElementById(id) as HTMLInputElement;

test("a new Mac: welcome, steps, vault folder refused, failed step retried, then the version offer", async () => {
  const calls: string[] = [];
  let listener: (e: { payload: string }) => void = () => {};
  let vaultTries = 0, modelTries = 0, starts = 0;
  (window as unknown as { __TAURI__: unknown }).__TAURI__ = {
    core: {
      invoke: async (cmd: string, a?: { step?: string; arg?: string | null }) => {
        calls.push(a?.step ? `${cmd}:${a.step}${a.arg ? `:${a.arg}` : ""}` : cmd);
        if (cmd === "setup_state")
          return { app_version: "0.3.0", home: "/Users/x", uv: false, kibo: false, vault: null, editable: false };
        if (cmd === "run_step") {
          listener({ payload: `${a!.step} 40%|##` });
          if (a!.step === "vault" && vaultTries++ === 0) {
            listener({ payload: "  /Users/x/Notas no está vacía. Elige una carpeta nueva o vacía." });
            return 1;
          }
          return a!.step === "models" && modelTries++ === 0 ? 1 : 0;
        }
        if (cmd === "start") return { url: "#interfaz", version: starts++ ? "0.3.0" : "0.4.0" };
        return null;
      },
    },
    event: { listen: async (_: string, f: typeof listener) => { listener = f; } },
    dialog: { open: async () => "/Users/x/Notas" },
    updater: { check: async () => null },
    process: { relaunch: async () => calls.push("relaunch") },
  };
  document.documentElement.innerHTML = page.replace(/<script>[\s\S]*<\/script>/, "");
  new Function(page.match(/<script>([\s\S]*)<\/script>/)![1])();

  await until(() => visible().join() === "welcome");
  expect([...document.querySelectorAll("#plan li")].map((li) => li.textContent)).toHaveLength(5);
  expect(el("vault").value).toBe("/Users/x/kibo-vault");
  el("pick").click();
  await until(() => el("vault").value === "/Users/x/Notas");

  el("go").click();  // uv, Core, then the vault folder is refused: back to the welcome screen with kibo init's reason
  await until(() => visible().join() === "welcome" && !el("welcome-error").hidden);
  expect(el("welcome-error").textContent).toContain("no está vacía");

  el("go").click();  // vault ok, the model download fails once and is retried
  await until(() => !el("failed").hidden);
  expect(el("line").textContent).toContain("models 40%");
  el("retry").click();

  await until(() => visible().join() === "ask");  // Core 0.4.0 over app 0.3.0: asks before going back
  expect(el("ask-text").textContent).toContain("0.4.0");
  el("yes").click();
  await until(() => location.hash === "#interfaz");
  expect(calls).toEqual([
    "setup_state", "run_step:uv", "run_step:kibo", "run_step:vault:/Users/x/Notas",
    "run_step:vault:/Users/x/Notas", "run_step:models", "run_step:models", "run_step:test",
    "start", "stop", "run_step:kibo", "start",
  ]);
});

test("the app was just updated: an older Kibo Core is brought up to the app's version without asking", async () => {
  const calls: string[] = [];
  let starts = 0;
  (window as unknown as { __TAURI__: unknown }).__TAURI__ = {
    core: {
      invoke: async (cmd: string, a?: { step?: string }) => {
        calls.push(a?.step ? `${cmd}:${a.step}` : cmd);
        if (cmd === "setup_state")
          return { app_version: "0.10.0", home: "/Users/x", uv: true, kibo: true, vault: "/Users/x/v", editable: false };
        if (cmd === "start") return { url: "#actualizada", version: starts++ ? "0.10.0" : "0.9.0" };
        return cmd === "run_step" ? 0 : null;
      },
    },
    event: { listen: async () => {} },
    dialog: { open: async () => null },
    updater: { check: async () => null },
    process: { relaunch: async () => {} },
  };
  document.documentElement.innerHTML = page.replace(/<script>[\s\S]*<\/script>/, "");
  new Function(page.match(/<script>([\s\S]*)<\/script>/)![1])();
  await until(() => location.hash === "#actualizada");
  expect(calls).toEqual(["setup_state", "start", "stop", "run_step:kibo", "start"]);
});
