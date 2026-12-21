# Desktop Architecture (Windows and macOS)

**Status: a development shell runs on Windows 11 (v1.130.0, `apps/desktop`).** It opens a native Tauri window, starts the local API and web app from the checkout (or reuses ones already running) and stops what it started on exit. Packaging Python and Node, native commands and signing come next (DESKTOP_INSTALLATION.md). Signed installers need code-signing certificates (paid). A macOS build needs a Mac. Per the owner's rule, no desktop feature is marked complete until it has been tested on real Windows and macOS machines.

**Already built and usable by the desktop app:**
- local FFmpeg processing with hardware encoders, verified by a real test encode (NVIDIA, Intel Quick Sync, AMD, Apple VideoToolbox, CPU fallback);
- the hardware compatibility check (v1.124.0);
- native sign-in with the refresh token in the OS keychain (v1.123.0);
- the shared API contract (`packages/api-contract`);
- resumable chunked uploads;
- local transcription;
- the full editor and studio UI in Next.js.

## Shape: UI separate from native services
```
┌──────────────────────── DataYade Desktop (Tauri 2) ─────────────────────────┐
│  UI: the shared Next.js/React app (static export), same screens as the web  │
│      talks only to (a) the DataYade API over HTTP and (b) native commands   │
│      through one typed bridge module (lib/native.ts) that is absent on web  │
├──────────────────────────────────────────────────────────────────────────────┤
│  Native services (Rust, Tauri plugins and commands)                         │
│   devices      camera/microphone/display enumeration, multiple inputs       │
│   capture      screen and window capture (WebView2 getDisplayMedia on       │
│                Windows; ScreenCaptureKit on macOS where WKWebView lacks it) │
│   secrets      OS keychain: Windows Credential Manager / macOS Keychain     │
│   files        open/save dialogs, reveal in Explorer/Finder, drag and drop  │
│   notify       native notifications (export done, guest waiting)            │
│   updater      signed automatic updates (Tauri updater)                     │
│   crash        crash reports through a provider adapter, off until chosen   │
│   sidecars     local DataYade API (Python, packaged) + FFmpeg/FFprobe       │
└──────────────────────────────────────────────────────────────────────────────┘
        │ local mode: http://127.0.0.1:<random port> (sidecar API, SQLite, local media folder)
        │ cloud mode: https://api.<domain> (hosted API, Postgres, R2)
```
The UI never calls Rust directly from components. `lib/native.ts` exposes `isDesktop()` and typed functions, and every screen still works on the web without it.

## Processing modes
| Mode | Where the API, database and media live | Rendering | When |
|---|---|---|---|
| Local | sidecar API on this computer, SQLite, local folder | FFmpeg on this computer, hardware encoder if one works | default; offline; no account needed beyond a local one |
| Cloud | hosted API | server workers (cloud GPU only per requested job) | collaboration, mobile access, sync |

- The user chooses per workspace.
- The hardware check (`GET /api/v1/system/capabilities`, the "This computer" panel) tells them what this machine can do.
- Ordinary local editing never needs a paid cloud GPU.
- The check already reports "Cloud processing: not configured" honestly.

## Hardware detection and fallback (built: v1.124.0)
- **Gathered:** CPU model and threads, memory, free disk where media is stored, graphics adapters, FFmpeg version, and every hardware encoder in the FFmpeg build, each confirmed by a real one-frame encode, not just listed.
- **Rules:**
  - Fail: no FFmpeg, under 4 GB memory, under 5 GB disk.
  - Warn: no working hardware encoder (CPU encoding still works), under 8 GB memory, under 4 threads, under 20 GB disk, captions not installed, live keys missing.
- **Fallback:** exports pick the first working hardware H.264 encoder (NVIDIA, Intel, AMD, Apple), else libx264 on the CPU. "Check again" re-probes, so a new driver or FFmpeg is noticed without a restart.
- **Checked on:** Windows 11, i7-8550U, Intel UHD 620. Quick Sync works there; NVENC and AMF are present in the FFmpeg build but correctly found unusable. Not yet run on macOS.

## Feature plan
| # | Requirement | Approach | State |
|---|---|---|---|
| 1 | Full live studio | same studio UI; LiveKit JS in WebView2/WKWebView | web studio built; desktop untested |
| 2 | Multiple cameras and microphones | several local tracks published to the room; device enumeration native or `enumerateDevices` | not built |
| 3 | Screen and window capture | WebView2 supports getDisplayMedia; macOS through a ScreenCaptureKit plugin | web share built; native not built |
| 4 | Guests and real-time | LiveKit (as web) | built on web |
| 5 | Audio mixing and monitoring | Web Audio graph per input (gain, meter, mute, monitor output choice) | not built (also a parity gap on web) |
| 6 | Multitrack editing | the web editor | built on web |
| 7 | Local FFmpeg rendering | FFmpeg sidecar run by the local API | built (local mode is how DataYade runs today) |
| 8 | GPU acceleration | hardware encoders with real probes, fallback to CPU | built |
| 9 | Local AI through configurable engines | engine adapters: CTranslate2 (faster-whisper, built), ONNX Runtime and llama.cpp-compatible servers planned; each declares its capabilities | transcription built |
| 10 | Local media library and projects | local mode = the full library on disk | built |
| 11 | Background, resumable uploads | chunked resumable upload API (built) run from the native side so it continues with the window closed | API built; native runner not built |
| 12 | Offline editing | local mode works offline; cloud projects cached for offline edits | local built; offline cache not built |
| 13 | Sync across desktop, web, mobile | projects are revisioned documents (409 on conflict) and media is content-addressed (SHA-256): sync pushes changed documents and missing media by hash | design only |
| 14 | Notifications, files, system integration | Tauri plugins | notifications built (v1.131.0: export finished/failed); files and system integration not built |
| 15 | Updates and crash reporting | Tauri updater with signed update manifests; crash adapter | not built |

## Security
- Refresh tokens live in the OS keychain (native sign-in mode), never in files or local storage.
- The local API sidecar listens on 127.0.0.1 only, on a random port, with a per-launch secret shared with the UI.
- The Tauri capability allow-list exposes only the commands above. The content security policy allows only the app's own origin and the configured API.
- Updates are signed; the app refuses unsigned update packages.

## Distribution risks
- **FFmpeg licence:** the FFmpeg build used now (a GPL "full" build) can't simply be bundled in a closed-source installer. Options: ship an LGPL build and rely on hardware encoders plus a separately installed encoder, or download FFmpeg on first run with the user's consent. Legal review before release.
- **Python sidecar size:** a packaged Python API with transcription is hundreds of MB. Transcription can stay an optional download.
- **macOS:** WKWebView's support for screen capture and some codecs is weaker than Chromium's, so native plugins are needed.
