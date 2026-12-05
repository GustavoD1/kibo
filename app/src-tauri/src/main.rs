//! Kibo.app: a native window around `kibo serve`. No interface and no Kibo logic live here (spec §5).
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU16, AtomicU32, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::webview::NewWindowResponse;
use tauri::{AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder};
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

/// `kibo` from $KIBO_BIN, then the usual install folders, then PATH.
fn find_kibo(env_bin: Option<String>, home: &Path, path: &str) -> Option<PathBuf> {
    env_bin.map(PathBuf::from).into_iter()
        .chain(usual_dirs(home).into_iter().map(|d| d.join("kibo")))
        .chain(std::env::split_paths(path).map(|d| d.join("kibo")))
        .find(|p| p.is_file())
}

/// The one JSON line `kibo serve` prints first: {"port": …, "token": …, …}.
fn parse_ready(line: &str) -> Option<(u16, String)> {
    let v: serde_json::Value = serde_json::from_str(line.trim()).ok()?;
    let port = u16::try_from(v["port"].as_u64()?).ok()?;
    let token = v["token"].as_str().filter(|t| !t.is_empty())?.to_string();
    Some((port, token))
}

fn last_lines(text: &str, n: usize) -> String {
    let lines: Vec<&str> = text.lines().filter(|l| !l.trim().is_empty()).collect();
    lines[lines.len().saturating_sub(n)..].join("\n")
}

/// Start `kibo serve`; its stderr goes to ~/Library/Logs/Kibo/serve.log. Returns the child, port and token.
fn start_server(home: &Path) -> Result<(Child, u16, String), String> {
    let path = std::env::var("PATH").unwrap_or_default();
    let kibo = find_kibo(std::env::var("KIBO_BIN").ok(), home, &path).ok_or(
        "No encuentro el comando kibo. Instálalo con:\nuv tool install --python 3.13 git+https://github.com/GustavoD1/kibo",
    )?;
    let logs = home.join("Library/Logs/Kibo");
    let _ = std::fs::create_dir_all(&logs);
    let log = logs.join("serve.log");
    let err = File::create(&log).map_err(|e| format!("No puedo escribir {}: {e}", log.display()))?;
    // The engine runs whisperkit-cli, uv and the AI CLIs: give it the usual folders, as the nightly close does.
    let full_path = std::env::join_paths(usual_dirs(home).into_iter().chain(std::env::split_paths(&path)))
        .map_err(|e| e.to_string())?;
    let mut child = Command::new(&kibo)
        .arg("serve")
        .env("PATH", full_path)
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
        Some((port, token)) => {
            // Keep draining stdout so a chatty engine never blocks on a full pipe.
            std::thread::spawn(move || std::io::copy(&mut out, &mut std::io::sink()));
            Ok((child, port, token))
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
    if matches!(url.scheme(), "http" | "https") {
        let _ = Command::new("/usr/bin/open").arg(url.as_str()).spawn();
    }
}

/// The window opens at once on the local «Arrancando Kibo…» page (app/ui), and moves to the backend when it is up.
fn open_window(app: &AppHandle) -> tauri::Result<WebviewWindow> {
    WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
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
        .manage(Server(Mutex::new(None)))
        .setup(move |app| {
            // Another app may own Option+Space: Kibo still opens, just without the shortcut.
            let _ = app.global_shortcut().register(option_space);
            open_window(app.handle())?;
            let handle = app.handle().clone();
            let home = PathBuf::from(std::env::var("HOME").unwrap_or_default());
            std::thread::spawn(move || match start_server(&home) {
                Ok((child, port, token)) => {
                    *handle.state::<Server>().0.lock().unwrap() = Some(child);
                    PORT.store(port, Ordering::SeqCst);
                    let url: Url = format!("http://127.0.0.1:{port}/?t={token}").parse().expect("valid url");
                    match handle.get_webview_window("main") {
                        Some(w) => {
                            if let Err(e) = w.navigate(url) {
                                fail(&handle, format!("No pude abrir la interfaz: {e}"));
                            }
                        }
                        None => handle.exit(0), // the owner closed the window while Kibo was starting
                    }
                }
                Err(msg) => fail(&handle, msg),
            });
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ready_line_gives_port_and_token() {
        let line = r#"{"port": 51717, "token": "abc-_9", "version": "0.2.0", "pid": 7}"#;
        assert_eq!(parse_ready(line), Some((51717, "abc-_9".to_string())));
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
        assert_eq!(find_kibo(None, &home, "/usr/bin:/bin"), Some(bin.join("kibo")));
        // $KIBO_BIN wins when it exists, and is skipped when it does not.
        let other = home.join("kibo-dev");
        std::fs::write(&other, "").unwrap();
        assert_eq!(find_kibo(Some(other.display().to_string()), &home, ""), Some(other));
        assert_eq!(find_kibo(Some("/nope/kibo".into()), &home, ""), Some(bin.join("kibo")));
        std::fs::remove_dir_all(&home).unwrap();
    }

    #[test]
    fn last_lines_keeps_the_tail() {
        assert_eq!(last_lines("a\n\nb\nc\n", 2), "b\nc");
        assert_eq!(last_lines("", 3), "");
    }
}
