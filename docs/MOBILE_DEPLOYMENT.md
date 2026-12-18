# Mobile Build, Testing and App-Store Deployment

**Status: nothing built or published.** Steps marked **(owner)** create accounts, cost money or install large tools, and wait for the owner's go-ahead.

## What this machine has (checked 2026-12-18)
| Tool | Present | Needed for |
|---|---|---|
| Node.js | yes (v26) | Expo |
| Java JDK 17 | no | Android builds |
| Android SDK / Android Studio / emulator | no | local Android builds and emulator testing |
| macOS + Xcode | no (Windows PC) | local iOS builds; iOS needs a Mac or a cloud build |

## Setup (owner approval needed first)
1. **New packages:** create `apps/mobile` with Expo and add the native modules listed in MOBILE_ARCHITECTURE.md (Expo SDK, LiveKit React Native, expo-camera, expo-secure-store, expo-file-system, expo-notifications…). That is several hundred MB of npm downloads.
2. **Android tooling (local, free):** JDK 17 and Android Studio (SDK + emulator), several GB.
3. **Or cloud builds:** Expo Application Services (EAS) builds Android and iOS without local SDKs. Needs an Expo account; the free plan has a limited number of builds a month (check current limits).
4. **Testing on a real phone:** install the development build on an Android phone by USB or by link; iOS needs the Apple Developer account below.

## Development
```
cd apps/mobile
npx expo start --dev-client      # runs against the local API (set EXPO_PUBLIC_API_URL to the PC's LAN address)
```
The phone and the PC must be on the same network, and the API must accept the LAN address. The live studio also needs `DY_NODE_IP` set to the PC's LAN address (as for remote browsers today).

## Testing
| Layer | How |
|---|---|
| Shared logic (`packages/core`) | same `node --test` suites the web uses today |
| API contract | `apps/api/tests/test_contract.py`; typed client generated from it |
| Native sign-in | `apps/api/tests/test_native_auth.py` (built) |
| Components | Jest with `jest-expo` and React Native Testing Library (new packages) |
| End to end | Maestro flows on an emulator and a real device: sign in, record, upload with the network cut mid-way, join a studio, go live to the local test receiver |
| Devices | at least one low-end Android, one recent Android, one iPhone; portrait and landscape; screen reader on |
| Network | throttled and offline runs for uploads and the studio |

## Store deployment
### Google Play (owner)
1. Google Play Console developer account (one-time fee; check the current amount).
2. App signing by Google Play; upload key kept out of the repo.
3. Data safety form (camera, microphone, account data, usage), content rating, privacy policy URL.
4. Foreground service declarations for camera/microphone/media projection (Play requires a justification for each).
5. Internal testing track for the 10 beta testers, then closed testing, then production.

### Apple App Store (owner)
1. Apple Developer Program membership (yearly fee; check the current amount).
2. A Mac with Xcode, or EAS Build in the cloud.
3. App Store Connect: bundle id, privacy nutrition labels, usage descriptions for camera, microphone and photos.
4. Screen sharing needs a Broadcast Upload Extension with its own bundle id and an App Group.
5. TestFlight for beta testers, then App Review. Review checks in-app purchase rules for subscriptions.

## Release process
- Version and build number from one place (`app.config.ts`); release notes from CHANGELOG.md.
- Over-the-air updates (EAS Update) only for JavaScript changes; native changes need a store release.
- Crash reporting: a provider adapter like the others, off until chosen (owner).
