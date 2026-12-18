# Checklist A: StreamYard Parity

What StreamYard does, and where DataYade stands on each item. Reviewed against the code at v1.122.0 (265 API tests, 182 editor tests).

**Status** (from the master build prompt):
- **Verified:** automated tests, plus a real check (browser, real FFmpeg output, or the real LiveKit stack).
- **Tested:** automated tests only.
- **Implemented:** code exists but is not tested.
- **In development:** partly built.
- **Not started.**
- **Blocked:** needs something we don't have.

**Availability:**
- **Functional:** works with no credentials.
- **Dev simulation:** stands in for the real thing and is labelled as such.
- **Needs API credentials.**
- **Needs external infrastructure:** for example a public TURN server.
- **Not implemented.**

**Sources for the StreamYard feature list:**
- Earlier product knowledge.
- A web search on 2026-12-18 of StreamYard's product-update pages and review sites. These confirm: the browser studio with guests by link, multistreaming (the number of destinations depends on the plan), automatic and local recording, On-Air webinars, AI Clips (vertical captioned shorts), and multi-aspect-ratio streaming ("MARS").
- Plan limits and prices differ between sources and are not copied here.
- Re-check StreamYard's own site before treating this list as complete.

Evidence names point to `apps/api/tests/`, `apps/web/lib/*.test.ts` and PROJECT_STATUS.md sections.

## 1. Studio: camera, microphone, devices
| Feature | Status | Availability | Evidence / gap |
|---|---|---|---|
| Browser studio, no install | Verified | Functional | `/studio/...`, LiveKit self-hosted (`test_studio.py`); localhost only |
| Camera and microphone selection, preview | Verified | Functional | pre-broadcast check screen; test-pattern and "no camera" modes |
| Speaker (audio output) selection | Not started | Not implemented | no `setSinkId` yet |
| Audio level meter, mic test | Not started | Not implemented | |
| Echo cancellation / noise suppression / gain | Not started | Not implemented | browser defaults only, no controls |
| Camera resolution / frame rate choice | Not started | Not implemented | output quality (720p/1080p) is chosen for broadcast and recording, not per camera |
| Background blur, virtual backgrounds | Not started | Not implemented | needs a segmentation model in the browser |
| Camera mirroring (self view) | Not started | Not implemented | |
| Device switching during a session | In development | Functional | chosen before entering; not re-checked mid-session |

## 2. Guests and backstage
| Feature | Status | Availability | Evidence / gap |
|---|---|---|---|
| Invite guests by unique link | Verified | Functional | signed, revocable invites (`test_studio.py`) |
| Backstage (in the room, not on the stream) | Verified | Functional | `offstage` in the stage (`test_stage.py`) |
| Remove a guest | Tested | Functional | `participants/{id}/remove` (`test_studio.py`) |
| Mute a guest's microphone or camera | Not started | Not implemented | only a server helper (`livekit.mute_track`), not wired to an endpoint or button; guests can be put backstage (not heard on the stream) |
| Waiting room / admit before joining | Not started | Not implemented | guests with a valid link join directly |
| Co-host role and permissions | Not started | Not implemented | one host role and guests |
| Guest connection status, reconnection | In development | Functional | the LiveKit client reconnects; no host-side connection view |
| Up to 10 on screen (configurable) | In development | Needs external infrastructure | layouts handle any count; only tested with 2 tabs on one machine; other networks need TURN |
| Guest destinations (guest's own channel) | Not started | Not implemented | |

## 3. Screen sharing
| Feature | Status | Availability | Evidence / gap |
|---|---|---|---|
| Share screen / window / tab | Implemented | Functional | LiveKit screen share in `StudioRoom.tsx`; browser decides which surfaces are offered |
| Screen + camera layouts | Verified | Functional | `screen` layout (`lib/stage.test.ts`) |
| Screen audio | Not started | Not implemented | not requested when sharing |
| Presentation (slides) sharing | Not started | Not implemented | only as a shared window |

## 4. Layouts and scenes
| Feature | Status | Availability | Evidence / gap |
|---|---|---|---|
| Layouts: grid, speaker, side-by-side, solo, screen | Verified | Functional | `Stage.layout`; `lib/stage.test.ts` |
| Picture-in-picture, panel, custom drag-and-resize layouts | Not started | Not implemented | fixed layouts only |
| Saved scenes: create, apply, delete | Verified | Functional | `test_stage.py` |
| Scene thumbnails, number-key switching | Verified | Functional | v1.107.0, v1.108.0 |
| Duplicate / rename / reorder scenes | Not started | Not implemented | |
| Preview a scene before it goes live | Not started | Not implemented | the thumbnail is a drawing, not a program/preview monitor |

## 5. Branding and graphics
| Feature | Status | Availability | Evidence / gap |
|---|---|---|---|
| Logo (position, size) | Verified | Functional | `test_stage.py` (signed overlay URLs; PNG/JPEG/WebP only) |
| Background colour | Verified | Functional | |
| Background image or video | Not started | Not implemented | |
| Overlays (full-frame images) | Not started | Not implemented | |
| Lower third / name banner | Verified | Functional | `Stage.lower_third`; participant names on/off |
| Banners (on-screen text) | Verified | Functional | `Stage.banner`; one at a time, no scrolling ticker |
| Brand kits / saved themes, fonts | Not started | Not implemented | colours are set per stage |
| Intro / outro video, video clips during a stream | Not started | Not implemented | |
| Countdown timer | Not started | Not implemented | |
| QR codes on screen | Not started | Not implemented | |
| Background music / sound effects in the studio | Not started | Not implemented | |

## 6. Going live and multistreaming
| Feature | Status | Availability | Evidence / gap |
|---|---|---|---|
| Custom RTMP destination | Verified | Functional | real Egress to a local MediaMTX receiver; stream keys encrypted at rest (`test_broadcast.py`) |
| Several destinations at once | Verified | Functional | one Egress, several outputs (tested with two local receivers) |
| YouTube / Facebook / LinkedIn / Twitch via OAuth | Not started | Needs API credentials | developer accounts needed (ask first); RTMP keys work today |
| Stream title / description / privacy / thumbnail per platform | Not started | Needs API credentials | needs the platform APIs |
| Destination status and errors | Verified | Functional | status polling, automatic reconnect with backoff (v1.118.0–v1.119.0) |
| Stream quality setting | Verified | Functional | 720p / 1080p |
| Scheduled broadcasts | Not started | Not implemented | |
| Pre-recorded streams (stream a video file) | Not started | Not implemented | |
| Multi-aspect-ratio streaming (one show, 16:9 and 9:16) | Not started | Not implemented | |
| Broadcast minutes metering and limits | Verified | Functional | v1.59.0–v1.60.0 |

## 7. Recording
| Feature | Status | Availability | Evidence / gap |
|---|---|---|---|
| Cloud recording of the mixed show | Verified | Functional | Egress → library (`test_recordings.py`) |
| Recording into the editor as a project | Tested | Functional | `recordings/{id}/project` |
| Local recording (each person records locally, uploads in chunks) | Not started | Not implemented | resumable chunked upload exists (`test_uploads.py`) and is the base for it |
| Separate audio/video track per participant | Not started | Not implemented | one mixed track today |
| Pause / resume recording | Not started | Not implemented | |
| Recording quality up to 4K | Not started | Not implemented | 720p / 1080p |
| Download recordings | Verified | Functional | recordings are library assets |
| Consent notice for recording | Verified | Functional | red REC badge and notice before joining |

## 8. Audience
| Feature | Status | Availability | Evidence / gap |
|---|---|---|---|
| Studio chat (host and guests) | Verified | Functional | v1.88.0 onward (moderation, slow mode, blocked words, history for latecomers) |
| Viewer comments from YouTube / Facebook etc. on screen | Not started | Needs API credentials | |
| Polls | Verified | Functional | studio polls (v1.92.0); not shown on the stream |
| Q&A with upvotes | Verified | Functional | v1.94.0 |
| Comment highlighting on the stream | Not started | Not implemented | |

## 9. On-Air webinars
| Feature | Status | Availability | Evidence / gap |
|---|---|---|---|
| Webinar pages, registration, emails | Not started | Not implemented | mailer exists (dev backend) |
| Embedded player for large audiences | Not started | Needs external infrastructure | needs HLS/CDN delivery |
| Replays | Not started | Not implemented | |

## 10. After the show: editing, clips, captions
| Feature | Status | Availability | Evidence / gap |
|---|---|---|---|
| Edit recordings in the app | Verified | Functional | full multitrack editor (Checklist B) |
| Transcripts and captions (English) | Verified | Functional | faster-whisper, local; other languages postponed by the owner |
| Animated captions (word by word, spoken-word highlight) | Verified | Functional | v1.112.0, v1.120.0–v1.122.0 |
| AI Clips (find highlights, cut vertical shorts) | Not started | Not implemented | the pieces exist (transcript, vertical export, fill frame, captions); no highlight finder |
| Multiple aspect ratios from one edit | Verified | Functional | 16:9, 9:16, 1:1, 4:5 presets, fill frame, blurred fit |
| Downloads and exports | Verified | Functional | MP4 / MP3 / WAV, range export, chapters |

## 11. Teams, storage, account
| Feature | Status | Availability | Evidence / gap |
|---|---|---|---|
| Team members and roles | Verified | Functional | `test_members.py` |
| Storage quota and usage view | Verified | Functional | |
| Two-step sign-in | Verified | Functional | `test_mfa_email.py` |
| Social sign-in | Not started | Needs API credentials | |
| Mobile app | Not started | Not implemented | backend ready for native sign-in and a shared API contract (v1.123.0); app plan in MOBILE_ARCHITECTURE.md |
| Billing / subscriptions | Not started | Needs API credentials | plans and limits exist; no payment provider (paid account: ask first) |

## Summary of the largest parity gaps
1. Local per-participant recording with separate tracks (Module 6; StreamYard's main recording feature).
2. Studio device controls: speaker choice, level meter, noise suppression, mirroring, background blur.
3. Studio media: background images, overlays, intro/outro and video clips, countdown, QR codes, brand kits.
4. Waiting room and co-host role.
5. Platform OAuth destinations, viewer comments, scheduling (need developer accounts).
6. Webinars (On-Air).
7. AI Clips.
