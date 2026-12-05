fn main() {
    // Listing the app's commands makes them permission-gated: only the local start-up page may call them (capabilities/local.json).
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(
        tauri_build::AppManifest::new().commands(&["setup_state", "run_step", "start", "stop"]),
    ))
    .expect("failed to run tauri-build")
}
