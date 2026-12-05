import { api } from "./api";

export type Version = { installed: string; latest: string | null; newer: boolean; dev: boolean; error: string | null };

type Progress = { event: string; data: { contentLength?: number; chunkLength?: number } };
type Shell = {
  updater?: { check: (o: { timeout: number }) => Promise<{ downloadAndInstall: (f: (e: Progress) => void) => Promise<void> } | null> };
  process?: { relaunch: () => Promise<void> };
};
const shell = () => (window as unknown as { __TAURI__?: Shell }).__TAURI__;

/** Inside Kibo.app: the app updates itself (signed), then its start page brings Kibo Core to the same version. */
export const inApp = () => !!shell()?.updater && !!shell()?.process;

/** Installs `version`. In Kibo.app it relaunches when done; in a browser it installs Kibo Core and says to restart.
 *  `progress` gets 0..1 while the app downloads. */
export async function installUpdate(version: string, progress: (f: number) => void = () => {}): Promise<{ ok: boolean; message: string }> {
  const t = shell();
  if (!inApp() || !t) return api("/api/update", { method: "POST", body: JSON.stringify({ version }) });
  const u = await t.updater!.check({ timeout: 10000 });
  if (!u) return { ok: false, message: "No encuentro la actualización de la app en GitHub. Prueba más tarde." };
  let total = 0, got = 0;
  await u.downloadAndInstall((e) => {
    if (e.event === "Started") total = e.data.contentLength ?? 0;
    if (e.event === "Progress") { got += e.data.chunkLength ?? 0; if (total) progress(got / total); }
  });
  await t.process!.relaunch();
  return { ok: true, message: "" };
}
