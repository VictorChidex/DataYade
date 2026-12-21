fn main() {
    // Declare the app's own commands so capabilities can grant them one by one (allow-desktop-info, allow-notify).
    // Pages served from an address (the local web app) may only call commands a capability grants explicitly.
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .app_manifest(tauri_build::AppManifest::new().commands(&["desktop_info", "notify"])),
    )
    .expect("failed to run the Tauri build script");
}
