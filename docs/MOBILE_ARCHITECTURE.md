# Mobile Architecture (Android and iOS)

**Status: planned; no mobile app code exists yet.** What is built is the backend groundwork the apps need: native sign-in (refresh token in the OS keychain, v1.123.0) and the shared API contract (`packages/api-contract/openapi.json`, kept in sync by a test). Creating the Expo app needs new npm packages and tooling (owner approval: see MOBILE_DEPLOYMENT.md).

## The three experiences
| | Web (Next.js) | Desktop production | Mobile (Expo, React Native) |
|---|---|---|---|
| Role | everything, including the full editor | the web app in a desktop shell (Tauri, blocked: no Rust toolchain) or a desktop browser; long sessions, big screens, OBS-style production | record, go live, join as a guest, moderate, quick edits, captions, publish, notifications |
| Editing | full multitrack editor | full | practical: trim, split, reorder, captions, titles, aspect ratio; heavier edits open on the web |
| Rendering | server FFmpeg | server FFmpeg | server FFmpeg (never on the phone: battery and heat) |

All three use the same API, sign-in, database, storage, subscriptions (plans) and AI provider layer. No backend logic is written twice.

## Stack
| Need | Choice | Note |
|---|---|---|
| App framework | Expo (React Native) + TypeScript, Expo Router | development builds, not Expo Go, because WebRTC needs native modules |
| Live video | LiveKit React Native SDK (`@livekit/react-native`, `@livekit/react-native-webrtc`) | same LiveKit rooms and tokens as the web studio |
| Camera / microphone recording | `expo-camera` (video), `expo-audio` | local files first, uploaded afterwards |
| Playback | `expo-video` | streams proxies from signed URLs |
| Uploads | `expo-file-system` reading file slices + the existing resumable chunked upload API | resumes after app restarts and network loss |
| Secure storage | `expo-secure-store` (Keychain / Android Keystore) | holds the refresh token only |
| Push notifications | `expo-notifications` | needs Firebase Cloud Messaging and Apple Push credentials (accounts: owner) |
| Background work | `expo-task-manager` / background fetch for uploads where allowed | OS limits apply (below) |
| State and data | TanStack Query over the typed API client | offline cache of lists |
| Typed API client | generated from `packages/api-contract/openapi.json` | the generator is a new package: ask first |

## Shared code
```
packages/api-contract   OpenAPI document (built, kept in sync by apps/api/tests/test_contract.py)
packages/core           planned: pure TypeScript moved out of apps/web/lib (timeline operations, captions,
                        stage layout, chat/poll protocols) so web and mobile run the same tested logic
apps/web                Next.js
apps/mobile             Expo app (planned)
```
`apps/web/lib` is already free of React and DOM code for exactly this reason. Moving it into `packages/core` is a refactor with its tests (182) moving along.

## Sign-in on mobile (built)
- The app sends `X-DY-Client: native` on register, login, two-step login, refresh and logout.
- The refresh token comes back in the body, is stored with `expo-secure-store`, and is sent back in `X-DY-Refresh`. Rotation, replay detection and revoking the session family work exactly as for the web (`tests/test_native_auth.py`).
- A browser can't use native mode: any request with an `Origin` header is refused before anything is created, so a script on a web page can't read a refresh token.
- Access tokens (15 minutes) are kept in memory only.

## Permissions
| Permission | Android | iOS | When asked |
|---|---|---|---|
| Camera | `CAMERA` | `NSCameraUsageDescription` | first time the camera opens |
| Microphone | `RECORD_AUDIO` | `NSMicrophoneUsageDescription` | first recording or studio join |
| Screen sharing | MediaProjection consent each time (+ foreground service of type `mediaProjection`) | ReplayKit Broadcast Upload Extension (a separate app extension) | when the user taps Share screen |
| Notifications | `POST_NOTIFICATIONS` (Android 13+) | user prompt | after sign-in, with an explanation first |
| Photos / media library | `READ_MEDIA_VIDEO` / `READ_MEDIA_IMAGES` | `NSPhotoLibraryUsageDescription` | when importing |
| Background audio during a live call | foreground service (`microphone`, `camera`) with a visible notification | `UIBackgroundModes: audio, voip` | while in a studio |

Every prompt is asked at the moment it is needed, with a short reason in the app first. A refusal shows how to change it in Settings; the app keeps working without it where it can (for example, audio-only).

## Background behaviour (platform rules)
- **In a live studio:** audio keeps going in the background on both platforms. Camera video pauses on iOS when the app is backgrounded (system rule); Android can continue with a foreground service and a visible notification.
- **Uploads:** chunks continue while the app is open. In the background, iOS gives limited time (background URL session or background task). The upload resumes from the last confirmed chunk the next time the app opens, because the server keeps the session.
- **Rendering:** always on the server, so the phone can be closed. A push notification says when it's done.

## Poor networks
- Uploads are chunked and resumable (server side built and tested: `test_uploads.py`).
- LiveKit adapts video quality (simulcast) and reconnects by itself.
- Lists are cached and shown offline with a clear "offline" state; changes that need the server are refused with a message, not queued silently.

## Battery, memory, performance
- No on-device encoding of edits: the phone sends an edit document; FFmpeg renders on the server.
- Playback uses the low-resolution proxies the server already makes.
- Thumbnails and waveforms come from the server (already built).
- Recording at the chosen quality only (720p default on mobile).

## Screens and accessibility
- Phone and tablet layouts; portrait and landscape (the studio and recording are landscape-friendly).
- Dynamic type and screen readers (labels on every control), minimum 44 pt targets, colour contrast checked, reduced motion respected.

## Subscriptions on mobile
Plans and limits come from the same `plans` table. Selling a digital subscription inside an iOS or Android app normally has to go through Apple's and Google's in-app purchase systems, with their fees, and the rules differ by region. Decide before billing is built (owner); until then the app shows the plan and usage and links to account management on the web where store rules allow.

## Mobile feature scope and current state
| Feature | Backend ready | Mobile app |
|---|---|---|
| Register, sign-in, two-step, account | yes (+ native tokens) | not started |
| Projects (list, create, rename, trash) | yes | not started |
| Camera and microphone recording + resumable upload | yes (uploads) | not started |
| Live broadcasting and guest participation | yes (LiveKit, broadcast API) | not started |
| Screen sharing | LiveKit supports it | not started (iOS needs an extension) |
| Studio chat, polls, Q&A, moderation | yes (data channel protocols in `apps/web/lib`) | not started |
| Brand assets, overlays, templates, media library | yes (partly: see FEATURE_PARITY) | not started |
| AI image generation | built for a local NVIDIA GPU (desktop server only) | — |
| AI video generation | not built (blocked) | — |
| AI voice | not built | — |
| Transcription and captions | yes | not started |
| Editing (trim, split, captions), export | yes (timeline API, server render) | not started |
| Publishing and sharing | share sheet possible; platform publishing not built | not started |
| Push notifications | server side not built (needs FCM/APNs) | not started |
| Subscription and usage view | yes (plans, usage) | not started |
