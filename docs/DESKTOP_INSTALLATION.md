# Desktop: Build, Installation, Upgrade and Troubleshooting

**Status: no installer exists yet.** Items marked **(owner)** are downloads, paid certificates or accounts that need the owner's go-ahead.

## What the build needs
| Need | Windows | macOS |
|---|---|---|
| Rust toolchain (rustup, stable) | **(owner)** not installed here | **(owner)** |
| Tauri CLI and the Tauri npm packages | **(owner)** new packages | same |
| WebView | WebView2 (built into Windows 11; the installer bootstraps it on Windows 10) | WKWebView (built in) |
| C/C++ build tools | Visual Studio Build Tools (MSVC) **(owner)** | Xcode command line tools |
| A machine to build on | this PC | a Mac (Apple Silicon builds a universal binary for Intel too) **(owner)** |
| Code signing | Authenticode certificate (OV or EV; paid) **(owner)** | Apple Developer Program (paid yearly) for Developer ID signing and notarization **(owner)** |
| Python sidecar packaging | PyInstaller or similar (new package) **(owner)** | same |

## Supported systems (targets, not yet tested)
- Windows 10 (22H2) and Windows 11, 64-bit.
- macOS 12 Monterey or later, Apple Silicon and Intel.

**Minimum:** 4 GB memory, 4 threads, 5 GB free disk. **Recommended:** 8 GB or more and 20 GB free. The in-app hardware check ("This computer", on the account page) measures these on the actual machine.

## Build outputs
| Platform | Output | Signed |
|---|---|---|
| Windows | NSIS `.exe` installer and `.msi` | Authenticode (needs the certificate) |
| macOS | `.app` in a `.dmg`, universal (arm64 + x86_64) | Developer ID, notarized and stapled (needs the Apple account) |
| Updates | signed update bundles + `latest.json` manifest | Tauri updater key (free, kept secret) |

## Installation (planned behaviour)
1. Run the installer (Windows) or drag DataYade to Applications (macOS).
2. First launch: the hardware check runs; FFmpeg is set up (bundled LGPL build or a download with consent, decided at legal review); optional caption model offered as a download.
3. Choose **Local** (works offline, nothing leaves the computer) or **Cloud** (sign in to a hosted DataYade).
4. macOS asks for camera, microphone and screen-recording permission the first time each is used.

## Upgrades
- The app checks the signed update manifest at start and daily, downloads in the background and asks to restart.
- The local database is migrated forward on start (Alembic), as the web server does today. A backup copy of the database is taken before each migration.
- Downgrades are not supported. Restore the pre-upgrade backup instead.

## Uninstall
The app is removed; the user's projects and media stay in the data folder unless "remove my data" is ticked.

## Testing before any release (all on real machines)
- Install, first launch, hardware check, sign in (local and cloud), record, edit, export with and without a hardware encoder, live studio with a guest, screen capture, upgrade from the previous version, uninstall.
- Windows 10 and 11; macOS on Apple Silicon and Intel.
- Results recorded in PROJECT_STATUS.md. Until then nothing desktop-specific is called complete.

## Troubleshooting
| Symptom | Cause / fix |
|---|---|
| "Hardware video encoding" warns | No supported GPU encoder or driver. Exports use the CPU and still work. Update the graphics driver, then "Check again" |
| NVENC/AMF listed but not used | The FFmpeg build includes them but this computer has no such GPU; expected |
| Export fails: FFmpeg missing | Reinstall, or set the FFmpeg folder in settings (`DY_FFMPEG_DIR` in local mode) |
| Camera or screen is black on macOS | Grant permission in System Settings → Privacy & Security (Camera, Microphone, Screen Recording), then restart the app |
| Windows SmartScreen warns about the installer | Unsigned or new build; signed releases build reputation over time |
| Guests can't connect in local mode | Local mode's studio only reaches guests on the same network unless a public LiveKit/TURN is configured (cloud mode) |
| Captions unavailable | The caption model is an optional download; the hardware check says what is missing |
| Low disk warning | Recordings and exports are large; move the media folder or free space |
