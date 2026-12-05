//! Kibo.app: a native window around `kibo serve`. No interface and no Kibo logic live here (spec §5).
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::File;
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU16, AtomicU32, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::webview::NewWindowResponse;
use tauri::{AppHandle, Emitter, Manager, RunEvent, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

/// The `kibo serve` this app started; only this one is stopped on quit.
struct Server(Mutex<Option<Child>>);

/// Its port, once known: the only http origin the window may show.
static PORT: AtomicU16 = AtomicU16::new(0);

/// Its pid from the moment it is spawned: quitting during start-up must not leave it running.
static SPAWNED: AtomicU32 = AtomicU32::new(0);

/// Folders where `kibo` and the tools it calls usually live. An app opened from Finder gets PATH=/usr/bin:/bin.
fn usual_dirs(home: &Path) -> Vec<PathBuf> {
    vec![home.join(".local/bin"), "/opt/homebrew/bin".into(), "/usr/local/bin".into()]
}

/// A command (`kibo`, `uv`) from its env override, then the usual install folders, then PATH.
fn find_bin(name: &str, env_bin: Option<String>, home: &Path, path: &str) -> Option<PathBuf> {
    env_bin.map(PathBuf::from).into_iter()
        .chain(usual_dirs(home).into_iter().map(|d| d.join(name)))
        .chain(std::env::split_paths(path).map(|d| d.join(name)))
        .find(|p| p.is_file())
}

fn find_kibo(home: &Path) -> Option<PathBuf> {
    find_bin("kibo", std::env::var("KIBO_BIN").ok(), home, &std::env::var("PATH").unwrap_or_default())
}

/// PATH for the commands the app runs: the usual folders first (Finder gives /usr/bin:/bin only).
fn full_path(home: &Path) -> Result<std::ffi::OsString, String> {
    let path = std::env::var("PATH").unwrap_or_default();
    std::env::join_paths(usual_dirs(home).into_iter().chain(std::env::split_paths(&path))).map_err(|e| e.to_string())
}

/// The one JSON line `kibo serve` prints first: {"port": …, "token": …, "version": …}.
fn parse_ready(line: &str) -> Option<(u16, String, String)> {
    let v: serde_json::Value = serde_json::from_str(line.trim()).ok()?;
    let port = u16::try_from(v["port"].as_u64()?).ok()?;
    let token = v["token"].as_str().filter(|t| !t.is_empty())?.to_string();
    Some((port, token, v["version"].as_str().unwrap_or_default().to_string()))
}

/// `vault = "…"` from ~/.config/kibo/config.toml, the line `kibo init` writes (kibo/vaulttools/vaultpath.py).
fn vault_from_config(text: &str) -> Option<String> {
    text.lines().find_map(|l| {
        let (k, v) = l.split_once('=')?;
        (k.trim() == "vault").then(|| v.trim().trim_matches('"').to_string())
    })
}

/// `uv tool` writes `editable = …` in the receipt of an editable install: a development Core, never compared.
fn is_editable(receipt: &str) -> bool {
    receipt.contains("editable")
}

/// Calls `f` with every non-empty line of `r`, split on \n and on \r (download progress redraws one line with \r).
fn pump(r: impl Read, mut f: impl FnMut(String)) {
    let mut line = Vec::new();
    for b in BufReader::new(r).bytes().map_while(Result::ok) {
        if b == b'\n' || b == b'\r' {
            if !line.is_empty() {
                f(String::from_utf8_lossy(&line).into_owned());
                line.clear();
            }
        } else {
            line.push(b);
        }
    }
    if !line.is_empty() {
        f(String::from_utf8_lossy(&line).into_owned());
    }
}

/// Kibo Core of this exact version: the wheel of its release (uv needs no `git` for it, unlike git+https URLs).
/// $KIBO_INSTALL_FROM replaces it, to test the first launch with a local build.
fn core_spec(version: &str) -> String {
    std::env::var("KIBO_INSTALL_FROM").unwrap_or_else(|_| {
        format!("https://github.com/GustavoD1/kibo/releases/download/v{version}/kibo-{version}-py3-none-any.whl")
    })
}

/// The vault folder as typed: only a full path (or ~/…); a relative one would land wherever the app happens to run.
fn full_folder(arg: Option<String>) -> Result<String, String> {
    let folder = arg.unwrap_or_default().trim().to_string();
    if folder.starts_with('/') || folder == "~" || folder.starts_with("~/") {
        Ok(folder)
    } else {
        Err("Escribe la ruta completa de la carpeta, por ejemplo ~/kibo-vault.".into())
    }
}

/// The command behind each first-launch step.
fn step_command(step: &str, arg: Option<String>, home: &Path, version: &str) -> Result<Command, String> {
    let need = |name: &str| {
        let env = if name == "kibo" { std::env::var("KIBO_BIN").ok() } else { None };
        find_bin(name, env, home, &std::env::var("PATH").unwrap_or_default())
            .ok_or(format!("No encuentro el comando {name}."))
    };
    let cmd = |bin: PathBuf, args: &[&str]| {
        let mut c = Command::new(bin);
        c.args(args);
        c
    };
    Ok(match step {
        "uv" => cmd("/bin/sh".into(), &["-c", "curl -LsSf https://astral.sh/uv/install.sh | sh"]),
        "kibo" => cmd(need("uv")?, &["tool", "install", "--python", "3.13", "--force", &core_spec(version)]),
        "vault" => cmd(need("kibo")?, &["init", &full_folder(arg)?]),
        "models" => cmd(need("kibo")?, &["setup", "--descargar"]),
        "test" => cmd(need("kibo")?, &["tool", "status"]),
        _ => return Err(format!("Paso desconocido: {step}")),
    })
}

/// What the start-up page needs to decide between the welcome steps and a plain start.
#[tauri::command]
fn setup_state(app: AppHandle) -> serde_json::Value {
    let home = home();
    let path = std::env::var("PATH").unwrap_or_default();
    let read = |p: PathBuf| std::fs::read_to_string(p).unwrap_or_default();
    // shortcut: ignores $XDG_CONFIG_HOME, $KIBO_VAULT and $UV_TOOL_DIR (a Finder-launched app has none of them).
    let vault = vault_from_config(&read(home.join(".config/kibo/config.toml"))).filter(|v| Path::new(v).is_dir());
    serde_json::json!({
        "app_version": app.package_info().version.to_string(),
        "home": home.display().to_string(),
        "uv": find_bin("uv", None, &home, &path).is_some(),
        "kibo": find_kibo(&home).is_some(),
        "vault": vault,
        "editable": is_editable(&read(home.join(".local/share/uv/tools/kibo/uv-receipt.toml"))),
    })
}

/// Runs one first-launch step; each output line goes to the page as a `setup-line` event. Returns the exit code.
#[tauri::command]
async fn run_step(app: AppHandle, step: String, arg: Option<String>) -> Result<i32, String> {
    let version = app.package_info().version.to_string();
    tauri::async_runtime::spawn_blocking(move || {
        let home = home();
        let mut child = step_command(&step, arg, &home, &version)?
            .env("PATH", full_path(&home)?)
            .env("NO_COLOR", "1")
            .current_dir(&home)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .map_err(|e| format!("No pude ejecutar el paso {step}: {e}"))?;
        let (out, err) = (child.stdout.take().expect("piped"), child.stderr.take().expect("piped"));
        let a = app.clone();
        let t = std::thread::spawn(move || pump(err, |l| { let _ = a.emit("setup-line", l); }));
        pump(out, |l| { let _ = app.emit("setup-line", l); });
        let _ = t.join();
        Ok(child.wait().map_err(|e| e.to_string())?.code().unwrap_or(-1))
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Starts `kibo serve`; the page then moves to `url`. A failure is the error sheet, and the app quits.
#[tauri::command]
async fn start(app: AppHandle) -> Result<serde_json::Value, String> {
    let res = tauri::async_runtime::spawn_blocking(|| start_server(&home())).await.map_err(|e| e.to_string())?;
    match res {
        Ok((child, port, token, version)) => {
            *app.state::<Server>().0.lock().unwrap() = Some(child);
            PORT.store(port, Ordering::SeqCst);
            Ok(serde_json::json!({ "url": format!("http://127.0.0.1:{port}/?t={token}"), "version": version }))
        }
        Err(msg) => {
            fail(&app, msg.clone());
            Err(msg)
        }
    }
}

/// Stops the `kibo serve` this app started (before reinstalling Kibo Core at the app's version).
#[tauri::command]
async fn stop(app: AppHandle) -> Result<(), String> {
    tauri::async_runtime::spawn_blocking(move || stop_server(&app)).await.map_err(|e| e.to_string())
}

fn home() -> PathBuf {
    PathBuf::from(std::env::var("HOME").unwrap_or_default())
}

fn last_lines(text: &str, n: usize) -> String {
    let lines: Vec<&str> = text.lines().filter(|l| !l.trim().is_empty()).collect();
    lines[lines.len().saturating_sub(n)..].join("\n")
}

/// Start `kibo serve`; its stderr goes to ~/Library/Logs/Kibo/serve.log. Returns the child, port, token and version.
fn start_server(home: &Path) -> Result<(Child, u16, String, String), String> {
    // The release wheel, as the welcome steps install it: a Mac without Xcode tools has no `git`.
    let kibo = find_kibo(home).ok_or_else(|| {
        format!("No encuentro el comando kibo. Instálalo con:\nuv tool install --python 3.13 {}",
                core_spec(env!("CARGO_PKG_VERSION")))
    })?;
    let logs = home.join("Library/Logs/Kibo");
    let _ = std::fs::create_dir_all(&logs);
    let log = logs.join("serve.log");
    let err = File::create(&log).map_err(|e| format!("No puedo escribir {}: {e}", log.display()))?;
    // The engine runs whisperkit-cli, uv and the AI CLIs: give it the usual folders, as the nightly close does.
    let mut child = Command::new(&kibo)
        .args(["serve", "--exit-with-parent"]) // if this app dies without quitting (SIGTERM, crash), serve stops too
        .env("PATH", full_path(home)?)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(err)
        .spawn()
        .map_err(|e| format!("No pude arrancar {}: {e}", kibo.display()))?;
    SPAWNED.store(child.id(), Ordering::SeqCst);
    let mut out = BufReader::new(child.stdout.take().expect("piped stdout"));
    let mut line = String::new();
    let _ = out.read_line(&mut line);
    match parse_ready(&line) {
        Some((port, token, version)) => {
            // Keep draining stdout so a chatty engine never blocks on a full pipe.
            std::thread::spawn(move || std::io::copy(&mut out, &mut std::io::sink()));
            Ok((child, port, token, version))
        }
        None => {
            let _ = child.wait();
            SPAWNED.store(0, Ordering::SeqCst);
            let detail = last_lines(&std::fs::read_to_string(&log).unwrap_or_default(), 12);
            Err(format!("kibo serve no arrancó.\n\n{detail}\n\nRegistro: {}", log.display()))
        }
    }
}

/// SIGTERM first, so the backend saves its chats and frees the model it started; SIGKILL after 5 s.
fn stop_server(app: &AppHandle) {
    let Some(mut child) = app.state::<Server>().0.lock().unwrap().take() else {
        // Still starting: the child is not in the state yet.
        match SPAWNED.load(Ordering::SeqCst) {
            0 => return,
            pid => return unsafe { libc::kill(pid as libc::pid_t, libc::SIGTERM); },
        }
    };
    unsafe { libc::kill(child.id() as libc::pid_t, libc::SIGTERM) };
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(5) {
        if let Ok(Some(_)) = child.try_wait() {
            return;
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    let _ = child.kill();
    let _ = child.wait();
}

/// Links to anything but this backend open in the default browser (http/https only), never in the window.
fn open_outside(url: &Url) {
    #[cfg(feature = "e2e")]
    e2e::log(&format!("open {url}"));
    if matches!(url.scheme(), "http" | "https") {
        let _ = Command::new("/usr/bin/open").arg(url.as_str()).spawn();
    }
}

/// The window opens at once on the local «Arrancando Kibo…» page (app/ui), and moves to the backend when it is up.
fn open_window(app: &AppHandle) -> tauri::Result<WebviewWindow> {
    let builder = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()));
    #[cfg(feature = "e2e")]
    let builder = e2e::hook(builder);
    builder
        .title("Kibo")
        .inner_size(1200.0, 800.0)
        .min_inner_size(720.0, 480.0)
        .on_navigation(|u| {
            let backend = u.host_str() == Some("127.0.0.1") && u.port() == Some(PORT.load(Ordering::SeqCst));
            let ours = backend || u.scheme() == "tauri";
            if !ours {
                open_outside(u);
            }
            ours
        })
        .on_new_window(|u, _| {
            open_outside(&u);
            NewWindowResponse::Deny
        })
        .build()
}

/// The error as a sheet on the window (a dialog with no window never shows on macOS); OK quits.
fn fail(app: &AppHandle, msg: String) {
    let h = app.clone();
    let _ = app.run_on_main_thread(move || {
        let Some(w) = h.get_webview_window("main") else { return h.exit(1) };
        let quit = h.clone();
        h.dialog().message(msg).title("Kibo no ha podido arrancar").kind(MessageDialogKind::Error).parent(&w)
            .show(move |_| quit.exit(1));
    });
}

fn show_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
}

fn main() {
    let option_space = Shortcut::new(Some(Modifiers::ALT), Code::Space);
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, _, ev| {
                    if ev.state == ShortcutState::Pressed {
                        show_main(app);
                    }
                })
                .build(),
        )
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .invoke_handler(tauri::generate_handler![setup_state, run_step, start, stop])
        .manage(Server(Mutex::new(None)))
        .setup(move |app| {
            // Another app may own Option+Space: Kibo still opens, just without the shortcut.
            let _registered = app.global_shortcut().register(option_space).is_ok();
            #[cfg(feature = "e2e")]
            e2e::log(&format!("option+space registered: {_registered}"));
            // The start-up page (app/ui) drives the rest: welcome steps, updater, `start`, version check.
            open_window(app.handle())?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Kibo");
    // shortcut: if `kibo serve` dies while the window is open, the interface shows its reconnect notice; no restart yet.
    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            stop_server(handle);
        }
    });
}

/// Test-only build (`--features e2e`): runs the script in $KIBO_E2E_JS on every page the window loads and appends
/// each `document.title` it sets to $KIBO_E2E_LOG, so the real window can be driven and checked without a person.
#[cfg(feature = "e2e")]
mod e2e {
    use std::io::Write;
    use tauri::webview::PageLoadEvent;

    pub fn log(line: &str) {
        let Ok(path) = std::env::var("KIBO_E2E_LOG") else { return };
        if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(path) {
            let _ = writeln!(f, "{line}");
        }
    }

    pub fn hook<'a>(
        b: tauri::WebviewWindowBuilder<'a, tauri::Wry, tauri::AppHandle>,
    ) -> tauri::WebviewWindowBuilder<'a, tauri::Wry, tauri::AppHandle> {
        let js = std::env::var("KIBO_E2E_JS").ok().and_then(|p| std::fs::read_to_string(p).ok()).unwrap_or_default();
        b.on_page_load(move |w, p| {
            if p.event() == PageLoadEvent::Finished {
                let _ = w.eval(&js);
            }
        })
        .on_document_title_changed(|_, title| log(&title))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ready_line_gives_port_and_token() {
        let line = r#"{"port": 51717, "token": "abc-_9", "version": "0.2.0", "pid": 7}"#;
        assert_eq!(parse_ready(line), Some((51717, "abc-_9".to_string(), "0.2.0".to_string())));
    }

    #[test]
    fn ready_line_rejects_noise() {
        assert_eq!(parse_ready(""), None);
        assert_eq!(parse_ready("Traceback (most recent call last):"), None);
        assert_eq!(parse_ready(r#"{"port": 70000, "token": "x"}"#), None);
        assert_eq!(parse_ready(r#"{"port": 8080, "token": ""}"#), None);
    }

    #[test]
    fn finds_kibo_in_local_bin_without_path() {
        let home = std::env::temp_dir().join(format!("kibo-shell-test-{}", std::process::id()));
        let bin = home.join(".local/bin");
        std::fs::create_dir_all(&bin).unwrap();
        std::fs::write(bin.join("kibo"), "").unwrap();
        assert_eq!(find_bin("kibo", None, &home, "/usr/bin:/bin"), Some(bin.join("kibo")));
        // $KIBO_BIN wins when it exists, and is skipped when it does not.
        let other = home.join("kibo-dev");
        std::fs::write(&other, "").unwrap();
        assert_eq!(find_bin("kibo", Some(other.display().to_string()), &home, ""), Some(other));
        assert_eq!(find_bin("kibo", Some("/nope/kibo".into()), &home, ""), Some(bin.join("kibo")));
        std::fs::remove_dir_all(&home).unwrap();
    }

    #[test]
    fn last_lines_keeps_the_tail() {
        assert_eq!(last_lines("a\n\nb\nc\n", 2), "b\nc");
        assert_eq!(last_lines("", 3), "");
    }

    #[test]
    fn vault_comes_from_the_config_line() {
        assert_eq!(vault_from_config("vault = \"/Users/a/kibo-vault\"\nother = 1\n"), Some("/Users/a/kibo-vault".into()));
        assert_eq!(vault_from_config("# vault_old = x\nlang = \"es\"\n"), None);
        assert_eq!(vault_from_config(""), None);
    }

    #[test]
    fn editable_receipt_is_development() {
        assert!(is_editable(r#"requirements = [{ name = "kibo", editable = "/Users/gus/kibo" }]"#));
        assert!(!is_editable(r#"requirements = [{ name = "kibo", url = "https://x/kibo-0.3.0-py3-none-any.whl" }]"#));
    }

    #[test]
    fn pump_splits_on_newlines_and_carriage_returns() {
        let mut got = Vec::new();
        pump(&b"uno\n\n 10%|#\r 55%|###\rfin"[..], |l| got.push(l));
        assert_eq!(got, ["uno", " 10%|#", " 55%|###", "fin"]);
    }

    #[test]
    fn steps_have_their_commands() {
        let home = std::env::temp_dir().join(format!("kibo-step-test-{}", std::process::id()));
        let bin = home.join(".local/bin");
        std::fs::create_dir_all(&bin).unwrap();
        std::fs::write(bin.join("uv"), "").unwrap();
        let args = |c: &Command| c.get_args().map(|a| a.to_string_lossy().into_owned()).collect::<Vec<_>>();
        let c = step_command("kibo", None, &home, "0.3.0").unwrap();
        assert_eq!(c.get_program(), bin.join("uv"));
        assert_eq!(args(&c)[..5], ["tool", "install", "--python", "3.13", "--force"]);
        if std::env::var("KIBO_INSTALL_FROM").is_err() {
            assert_eq!(args(&c)[5], "https://github.com/GustavoD1/kibo/releases/download/v0.3.0/kibo-0.3.0-py3-none-any.whl");
        }
        assert!(step_command("nope", None, &home, "0.3.0").is_err());
        std::fs::write(bin.join("kibo"), "").unwrap();
        assert_eq!(args(&step_command("vault", Some("~/Notas ".into()), &home, "0.3.0").unwrap()), ["init", "~/Notas"]);
        for bad in [None, Some("".to_string()), Some("Notas".into()), Some("__BAD__/x".into())] {
            assert!(step_command("vault", bad, &home, "0.3.0").is_err());
        }
        std::fs::remove_dir_all(&home).unwrap();
    }
}
