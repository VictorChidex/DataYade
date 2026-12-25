# Database Schema

Generated from the SQLAlchemy models in `apps/api/app/models.py` (the source of truth; Alembic migrations in `apps/api/migrations/versions` create it). SQLite in local development, PostgreSQL-compatible SQL only (no SQLite-specific features), so the same migrations run on PostgreSQL. Media files are never stored in the database: rows hold metadata and a storage key; the bytes live in the storage adapter (local filesystem now, S3-compatible later).

## Relationships

```mermaid
erDiagram
    workspaces ||--o{ assets : "workspace_id"
    users ||--o{ assets : "uploader_id"
    studios ||--o{ broadcasts : "studio_id"
    users ||--o{ email_tokens : "user_id"
    workspaces ||--o{ jobs : "workspace_id"
    workspaces ||--o{ memberships : "workspace_id"
    users ||--o{ memberships : "user_id"
    workspaces ||--o{ projects : "workspace_id"
    studios ||--o{ recordings : "studio_id"
    users ||--o{ refresh_tokens : "user_id"
    workspaces ||--o{ stream_destinations : "workspace_id"
    studios ||--o{ studio_invites : "studio_id"
    studios ||--o{ studio_requests : "studio_id"
    studios ||--o{ webinars : "studio_id"
    webinars ||--o{ webinar_registrations : "webinar_id"
    webinars ||--o{ webinar_questions : "webinar_id"
    webinars ||--o{ webinar_polls : "webinar_id"
    webinars ||--o{ webinar_chat : "webinar_id"
    studios ||--o{ local_takes : "studio_id"
    local_takes ||--o{ local_tracks : "take_id"
    workspaces ||--o{ studios : "workspace_id"
    workspaces ||--o{ workspace_invites : "workspace_id"
    plans ||--o{ workspaces : "plan_key"
```

## Tables

### `assets`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| workspace_id | varchar(32) | no | FK → workspaces.id, indexed |
| uploader_id | varchar(32) | no | FK → users.id |
| filename | varchar(255) | no |  |
| media_type | varchar(16) | no |  |
| mime | varchar(64) | no |  |
| size | bigint | no |  |
| sha256 | varchar(64) | no |  |
| storage_key | varchar(128) | no |  |
| meta | json | no |  |
| source | varchar(16) | no |  |
| tags | json | no |  |
| folder | varchar(80) | no |  |
| created_at | datetime | no |  |

unique(workspace_id, sha256)

### `notifications`
In-app notices for one person (migration 0033). Pruned after 30 days and beyond 200 per person; deleted with the account or the workspace.

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| user_id | varchar(32) | no | index |
| workspace_id | varchar(32) | no | index |
| kind | varchar(32) | no | export.done, export.failed, recording.ready, recording.failed, transcript.ready, transcript.failed, webinar.registration |
| text | varchar(300) | no | |
| link | varchar(200) | no | app path to open |
| read_at | datetime | yes | |
| created_at | datetime | no | index |

### `audit_log`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| actor_id | varchar(32) | yes |  |
| workspace_id | varchar(32) | yes | index; filled in on save from detail (workspace, studio, file, destination or invite); empty for account and platform events (migration 0032) |
| action | varchar(64) | no |  |
| detail | json | no |  |
| created_at | datetime | no |  |

### `broadcasts`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| studio_id | varchar(32) | no | FK → studios.id, indexed |
| egress_id | varchar(64) | no |  |
| status | varchar(16) | no |  |
| layout | varchar(16) | no |  |
| quality | varchar(16) | no |  |
| restarts | integer | no |  |
| retry_at | datetime | yes |  |
| destination_ids | json | no |  |
| error | varchar(300) | no |  |
| started_by | varchar(32) | no |  |
| started_at | datetime | no |  |
| ended_at | datetime | yes |  |

### `signup_requests`

A sign-up waiting for its emailed link (migration 0035). The account is only made when the link is opened; all pending rows for the address are then deleted, and expired ones are cleared on the next sign-up.

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| email | varchar(255) | no | indexed |
| name | varchar(120) | no |  |
| password_hash | varchar(255) | no | Argon2id |
| token_hash | varchar(64) | no | unique (only the hash of the emailed secret) |
| expires_at | datetime | no | 24 hours |
| created_at | datetime | no |  |

### `email_tokens`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| user_id | varchar(32) | no | FK → users.id, indexed |
| purpose | varchar(16) | no |  |
| data | varchar(255) | no |  |
| token_hash | varchar(64) | no | unique |
| expires_at | datetime | no |  |
| used_at | datetime | yes |  |
| created_at | datetime | no |  |

unique(token_hash)

### `jobs`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| workspace_id | varchar(32) | no | FK → workspaces.id, indexed |
| user_id | varchar(32) | no |  |
| project_id | varchar(32) | yes |  |
| kind | varchar(24) | no |  |
| status | varchar(16) | no |  |
| progress | double | no |  |
| params | json | no |  |
| result_asset_id | varchar(32) | yes |  |
| error | varchar(2000) | no |  |
| idempotency_key | varchar(64) | yes |  |
| created_at | datetime | no |  |
| finished_at | datetime | yes |  |

### `login_throttle`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| key | varchar(64) | no | PK |
| failures | integer | no |  |
| locked_until | datetime | yes |  |
| updated_at | datetime | no |  |

### `memberships`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| user_id | varchar(32) | no | FK → users.id, indexed |
| workspace_id | varchar(32) | no | FK → workspaces.id, indexed |
| role | varchar(16) | no |  |

unique(user_id, workspace_id)

### `plans`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| key | varchar(32) | no | PK |
| name | varchar(64) | no |  |
| limits | json | no |  |

### `projects`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| workspace_id | varchar(32) | no | FK → workspaces.id, indexed |
| name | varchar(160) | no |  |
| kind | varchar(24) | no | video \| audio (v1.167.0: chosen by the user or the starter; sets the editor's default export) |
| review_status | varchar(16) | no | approval stage: "" \| review \| approved \| changes (migration 0034) |
| review_note | varchar(300) | no | the last request's or decision's note |
| review_requested_by | varchar(32) | no | user who asked for the review |
| reviewed_by | varchar(32) | no | owner/admin who decided |
| review_revision | integer | yes | the revision asked about or approved (a later revision = edited since) |
| review_at | datetime | yes | |
| revision | integer | no |  |
| folder | varchar(80) | no |  |
| is_template | boolean | no |  |
| document | json | no |  |
| created_at | datetime | no |  |
| updated_at | datetime | no |  |
| deleted_at | datetime | yes |  |
| trash_warned_at | datetime | yes | when owners/admins were emailed that it's about to be removed for good (cleared on delete and restore; migration 0031) |

### `image_jobs`
AI pictures made from a text prompt on the server's GPU (migration 0040).

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| workspace_id | varchar(32) | no | index |
| user_id | varchar(32) | no | who asked |
| prompt | varchar(500) | no | |
| negative | varchar(300) | no | what to leave out |
| width, height | int | no | 512×512, 768×512 or 512×768 |
| steps | int | no | 10 to 40 |
| seed | bigint | no | the same seed and prompt give the same picture |
| status | varchar(16) | no | queued, running, ready, failed |
| error | varchar(300) | no | |
| asset_id | varchar(32) | no | the picture in `assets` (source "ai", tag "ai") |
| engine | varchar(80) | no | |
| seconds | float | no | time to make it |
| created_at, finished_at | timestamptz | no / yes | |

### `audio_jobs`
AI audio: voiceovers from text (kind `voice`) and voice clean-ups of library files (kind `clean`) (migration 0041).

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| workspace_id | varchar(32) | no | index |
| user_id | varchar(32) | no | who asked |
| kind | varchar(16) | no | voice, clean |
| text | varchar(3000) | no | the script (voice) or the source file name (clean) |
| voice | varchar(20) | no | Kokoro voice id |
| speed | float | no | 0.5 to 2 |
| source_id | varchar(32) | no | the file being cleaned |
| status | varchar(16) | no | queued, running, ready, failed |
| error | varchar(300) | no | |
| asset_id | varchar(32) | no | the result in `assets` (source "ai") |
| engine | varchar(40) | no | |
| seconds | float | no | time it took |
| result_seconds | float | no | length of the result |
| created_at, finished_at | timestamptz | no / yes | |

### `recordings`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| studio_id | varchar(32) | no | FK → studios.id, indexed |
| workspace_id | varchar(32) | no | indexed |
| egress_id | varchar(64) | no |  |
| status | varchar(16) | no |  |
| quality | varchar(8) | no |  |
| asset_id | varchar(32) | yes |  |
| error | varchar(300) | no |  |
| started_by | varchar(32) | no |  |
| started_at | datetime | no |  |
| ended_at | datetime | yes |  |
| parts | integer | no | pieces recorded between pauses, joined on import (migration 0038) |
| paused_at | datetime | yes | set while paused |
| paused_s | float | no | time spent paused, left out of cost |

### `refresh_tokens`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| user_id | varchar(32) | no | FK → users.id, indexed |
| family_id | varchar(32) | no | indexed |
| token_hash | varchar(64) | no | unique |
| family_started_at | datetime | no |  |
| created_at | datetime | no |  |
| expires_at | datetime | no |  |
| rotated_at | datetime | yes |  |
| revoked_at | datetime | yes |  |
| user_agent | varchar(200) | no |  |
| ip | varchar(64) | no |  |

unique(token_hash)

### `stream_destinations`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| workspace_id | varchar(32) | no | FK → workspaces.id, indexed |
| name | varchar(80) | no |  |
| platform | varchar(20) | no |  |
| rtmp_url | varchar(300) | no |  |
| key_encrypted | varchar(600) | no |  |
| key_hint | varchar(8) | no |  |
| created_by | varchar(32) | no |  |
| created_at | datetime | no |  |

### `local_takes`
A "record everyone locally" session in a studio (migration 0021). Deleted with the studio.
| Column | Type | Null | Notes |
|---|---|---|---|
| id | string(32) | no | primary key |
| studio_id | string(32) | no | FK studios.id, index |
| workspace_id | string(32) | no | index |
| started_by | string(32) | no | the account the files are filed under (the studio's creator when a co-host starts it) |
| started_at | datetime | no |  |
| ended_at | datetime | yes | null while recording |

### `local_tracks`
One participant's file in a local take, arriving in chunks into a `.part` file (migration 0021). Unfinished ones idle for a day are dropped by the purge; bytes in flight count against the storage quota.
| Column | Type | Null | Notes |
|---|---|---|---|
| id | string(32) | no | primary key |
| take_id | string(32) | no | FK local_takes.id, index |
| workspace_id | string(32) | no | index |
| identity | string(64) | no | room identity of the person recording |
| name | string(80) | no | their display name |
| received | bigint | no | bytes so far |
| status | string(12) | no | uploading, ready or failed |
| asset_id | string(32) | yes | the library file once ready |
| error | string(200) | no |  |
| created_at | datetime | no |  |
| updated_at | datetime | no |  |

### `webinars`
A scheduled event broadcast from a studio, with a public page (migration 0022). Deleted with its workspace, or by the host.
| Column | Type | Null | Notes |
|---|---|---|---|
| id | string(32) | no | primary key |
| workspace_id | string(32) | no | FK workspaces.id, index |
| studio_id | string(32) | no | FK studios.id, index |
| slug | string(24) | no | unique; the public link /e/{slug} (random, 12 characters) |
| title | string(140) | no |  |
| description | string(2000) | no |  |
| starts_at | datetime | no |  |
| duration_minutes | int | no | 5-600 |
| status | string(12) | no | scheduled, live (registered people can watch) or ended |
| registration_open | bool | no |  |
| max_attendees | int | no | default 500 |
| replay_asset_id | string(32) | yes | library video or audio shown after the event |
| reminders | bool | no | email registrants a day before and ~15 min before (migration 0024, default on) |
| created_by | string(32) | no |  |
| replay_email | bool | no | email registrants once the replay is ready after the end (default on; migration 0028) |
| chat_words | json | no | words and phrases masked with asterisks in its chat, lower-case, up to 100 (migration 0047; default []) |
| cancelled | integer | no | registrations taken back, the count only (their details are deleted); migration 0051, default 0 |
| ended_at | datetime | yes | when the status became ended (cleared if reopened); replay emails go out within 7 days of it |
| created_at | datetime | no |  |

### `webinar_registrations`
People who signed up for a webinar (migration 0022): personal data of people without an account, visible to the workspace's editors. Deleted with the webinar or the workspace; exported (without the link hash) in a member's data export.
| Column | Type | Null | Notes |
|---|---|---|---|
| id | string(32) | no | primary key |
| webinar_id | string(32) | no | FK webinars.id, index; unique with email |
| name | string(80) | no |  |
| email | string(254) | no | lower-cased |
| token_hash | string(64) | no | SHA-256 of the personal watch link's secret, index |
| token_sealed | string(400) | no | the same secret encrypted with the server key (secretbox), so reminders can carry the link; empty for older rows; left out of exports (migration 0024) |
| tz_offset | int | yes | minutes east of UTC at the event's start, from the registrant's browser (migration 0025); emails use it |
| tz_label | string(16) | no | the browser's short name for that zone ("EST", "GMT+1"); replaced by UTC±hh:mm if it looks odd |
| reminded_day_at | datetime | yes | when the day-before reminder went out (cleared when the start moves) |
| replay_sent_at | datetime | yes | when the "replay is ready" email went out (migration 0028) |
| waitlisted | bool | no | signed up while it was full; moves up oldest-first when a seat frees (migration 0029) |
| live_seconds / replay_seconds | int | no | time spent watching live / the replay, from the event page's 30 s heartbeats (migration 0026) |
| seen_at / seen_mode | datetime / string(8) | yes / no | the last heartbeat and what it was for (live, replay, or empty after they left): "watching now" |
| reminded_soon_at | datetime | yes | when the starting-soon reminder went out |
| created_at | datetime | no |  |
| watched_live_at | datetime | yes | first time they joined live |
| watched_replay_at | datetime | yes | first time they opened the replay |

### `webinar_questions`
Questions a webinar's registered audience sent in (migration 0023). Deleted with the webinar or the workspace; part of a member's data export.
| Column | Type | Null | Notes |
|---|---|---|---|
| id | string(32) | no | primary key |
| webinar_id | string(32) | no | FK webinars.id, index |
| registration_id | string(32) | no | who asked (index) |
| text | string(500) | no | spaces collapsed |
| status | string(12) | no | open, answered or hidden (hidden: only the host sees it) |
| votes | json | no | registration ids that upvoted |
| created_at | datetime | no |  |

### `webinar_polls`
Multiple-choice polls the host puts to a webinar's audience (migration 0027). Deleted with the webinar or the workspace; part of a member's data export.
| Column | Type | Null | Notes |
|---|---|---|---|
| id | string(32) | no | primary key |
| webinar_id | string(32) | no | FK webinars.id, index |
| question | string(200) | no | spaces collapsed |
| options | json | no | 2 to 6 different answers, up to 80 characters each |
| status | string(8) | no | draft (only the host sees it), open (viewers vote) or closed (results for everyone) |
| multi | boolean | no | viewers may pick several answers (migration 0046; default false) |
| correct | JSON | no | quiz: the right answers' indexes, [] for an ordinary poll; viewers get them once the poll is closed (migration 0052) |
| votes | json | no | registration id -> answer index, or with multi a sorted list of them (one vote each, changeable while open) |
| created_at | datetime | no |  |

### `webinar_reactions`
Reaction totals per webinar (migration 0042). Who tapped is not kept.

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| webinar_id | varchar(32) | no | PK (with emoji) |
| emoji | varchar(8) | no | PK |
| count | integer | no | default 0, raised with one atomic UPDATE per tap |

### `webinar_chat`
Chat messages during a live webinar (migration 0030). Deleted with the webinar or workspace, and a viewer's own messages when they cancel; part of a member's data export.
| Column | Type | Null | Notes |
|---|---|---|---|
| id | int | no | primary key, increasing (pages ask for messages after an id) |
| webinar_id | string(32) | no | FK webinars.id, index |
| registration_id | string(32) | no | the viewer who wrote it (index), empty for the host's side |
| user_id | string(32) | no | the host-side member who wrote it, empty for viewers |
| name | string(80) | no | as shown: a viewer's first name, a member's name |
| text | string(300) | no | spaces collapsed |
| hidden | bool | no | removed by the host (viewers stop seeing it) |
| reply_to | integer | yes | the message of the same webinar it answers (migration 0048); viewers see "a removed message" once the host hides that one |
| reactions | JSON | no | emoji → who reacted (registration ids, or "u:" + user id for the host side); migration 0050, default {} |
| created_at | datetime | no |  |

### `studio_requests`
Guests in a studio's waiting room (migration 0019). Deleted after a day by the purge, and with the studio.
| Column | Type | Null | Notes |
|---|---|---|---|
| id | string(32) | no | primary key |
| studio_id | string(32) | no | FK studios.id, index |
| invite_id | string(32) | no | the link they used |
| name | string(60) | no | display name the guest typed |
| poll_hash | string(64) | no | SHA-256 of the guest's waiting secret |
| status | string(12) | no | waiting, admitted or denied |
| identity | string(40) | no | room identity they get once admitted |
| created_at | datetime | no |  |
| decided_at | datetime | yes |  |

### `studio_invites`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| studio_id | varchar(32) | no | FK → studios.id, indexed |
| token_hash | varchar(64) | no | unique, indexed |
| label | varchar(80) | no |  |
| allow_video | boolean | no |  |
| allow_audio | boolean | no |  |
| allow_screen | boolean | no |  |
| cohost | boolean | no | co-host link (migration 0019) |
| max_uses | integer | no |  |
| uses | integer | no |  |
| expires_at | datetime | no |  |
| revoked | boolean | no |  |
| created_by | varchar(32) | no |  |
| created_at | datetime | no |  |

### `studios`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| workspace_id | varchar(32) | no | FK → workspaces.id, indexed |
| name | varchar(120) | no |  |
| room_name | varchar(64) | no | unique |
| created_by | varchar(32) | no |  |
| created_at | datetime | no |  |
| stage | json | no |  |
| scenes | json | no |  |
| rundown | json | no | the show's steps `{steps: [{id, label, command, minutes, notes}], at, show_started, step_started}` (migration 0037; lengths, notes and clock v1.181.0) |
| waiting_room | boolean | no | guests wait until admitted (migration 0019) |

unique(room_name)

### `transcripts`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| asset_id | varchar(32) | no | unique, indexed |
| workspace_id | varchar(32) | no | indexed |
| status | varchar(16) | no |  |
| progress | double | no |  |
| language | varchar(8) | no |  |
| engine | varchar(40) | no |  |
| duration | double | no |  |
| segments | json | no |  |
| words | json | no |  |
| edited | boolean | no |  |
| error | varchar(300) | no |  |
| requested_by | varchar(32) | no |  |
| created_at | datetime | no |  |
| updated_at | datetime | no |  |

### `upload_sessions`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| workspace_id | varchar(32) | no | indexed |
| user_id | varchar(32) | no | indexed |
| filename | varchar(255) | no |  |
| size | bigint | no |  |
| received | bigint | no |  |
| created_at | datetime | no |  |
| updated_at | datetime | no |  |

### `usage_events`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| workspace_id | varchar(32) | no | indexed |
| user_id | varchar(32) | no |  |
| kind | varchar(32) | no |  |
| quantity | bigint | no |  |
| meta | json | no |  |
| created_at | datetime | no |  |

### `font_families`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(80) | no | PK ("gf-" + folder name) |
| source | varchar(16) | no | google (upload later) |
| workspace_id | varchar(32) | yes | indexed (uploads) |
| name | varchar(120) | no | indexed |
| designer, category, attribution, source_url, dir, date_added | varchar | no |  |
| classes, tags, subsets, styles, axes | json | no |  |
| classes_text, search | varchar(4000) | no | for filtering |
| variable, commercial | boolean | no |  |
| license | varchar(40) | no | OFL, Apache-2.0, UFL |
| installed_at | datetime | yes | all styles downloaded |

### `font_favorites`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| user_id | varchar(32) | no | PK |
| family_id | varchar(80) | no | PK |

### `font_uses`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| user_id | varchar(32) | no | PK |
| family_id | varchar(80) | no | PK |
| count | integer | no |  |
| used_at | datetime | no |  |

### `users`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| email | varchar(255) | no | unique, indexed |
| name | varchar(120) | no |  |
| password_hash | varchar(255) | no |  |
| is_admin | boolean | no |  |
| email_verified_at | datetime | yes |  |
| password_changed_at | datetime | yes |  |
| totp_secret | varchar(400) | yes |  |
| totp_enabled_at | datetime | yes |  |
| totp_last_step | bigint | no |  |
| recovery_hashes | json | no |  |
| editor_prefs | json | no | the editor's preferences (snap, zoom, caption style...), a flat object of up to 40 plain values; migration 0044 (v1.251.0) |
| notify_off | json | no | kinds of in-app notification this person turned off (export, recording, transcript, ai, project, webinar, broadcast); failures still come; migration 0045 (v1.264.0) |
| created_at | datetime | no |  |

### `workspace_invites`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| workspace_id | varchar(32) | no | FK → workspaces.id, indexed |
| email | varchar(255) | no | indexed |
| role | varchar(16) | no |  |
| token_hash | varchar(64) | no | unique |
| invited_by | varchar(32) | no |  |
| expires_at | datetime | no |  |
| accepted_at | datetime | yes |  |
| revoked | boolean | no |  |
| created_at | datetime | no |  |

unique(token_hash)

### `workspaces`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| id | varchar(32) | no | PK |
| name | varchar(120) | no |  |
| kind | varchar(16) | no |  |
| plan_key | varchar(32) | no | FK → plans.key |
| auto_captions | boolean | no |  |
| require_approval | boolean | no | projects export only once approved as they are now (migration 0049; default false) |
| brand_kits | json | no | saved looks for the workspace's studios (migration 0020) |
| studio_templates | json | no | saved shows `[{id, name, scenes, steps, custom, saved_at}]` loaded into any studio (migration 0039) |
| bookends | json | no | `{intro, outro}`: library file ids added to projects by "Add intro & outro" (migration 0036) |
| recording_retention_days | integer | no | delete studio recordings this old; 0 = keep (migration 0018) |
| created_at | datetime | no |  |

## Spec entities and where they live

| Spec entity | Table(s) |
|---|---|
| Users, Workspaces, WorkspaceMembers | `users`, `workspaces`, `memberships`, `workspace_invites` |
| Projects, VideoProjects, TimelineTracks, TimelineClips | `projects`: the timeline is a validated JSON document (`apps/api/app/timeline.py`), versioned with the row. Tracks and clips are not separate tables on purpose: the editor saves whole documents with optimistic concurrency, and the renderer and preview read the same document. Splitting them into tables is only worth it for real-time co-editing. |
| MediaAssets, GeneratedAssets, Thumbnails, Recordings (files) | `assets` (kind in `media_type`, tags, folder, SHA-256 for duplicate detection) |
| Recordings, RecordingTracks | `recordings` (one mixed track per recording today; per-participant tracks are not built: see FEATURE_PARITY.md) |
| Participants | not stored: LiveKit holds the live room; invites are `studio_invites` |
| Broadcasts, BroadcastDestinations | `broadcasts`, `stream_destinations` (stream keys encrypted at rest) |
| StudioScenes, SceneSources | `studios` (the stage and saved scenes as validated JSON: layout, logo, lower third, banner, backstage) |
| Transcripts, Captions | `transcripts` (segments and word timings; captions are timeline text clips) |
| AIJobs | `jobs` (render, transcription and proxy work, with progress and errors) |
| Templates, TemplateCategories | `projects` flagged as templates plus built-in starters (`app/starters.py`) |
| Analytics, usage | `usage_events` (exports, transcription and broadcast minutes), `audit_logs` |
| Plans | `plans` (config-driven limits) |
| BrandKits, Webinars, WebinarRegistrations, SocialAccounts, ScheduledPosts, Notifications, AIProviders | not built yet: see DEVELOPMENT_ROADMAP.md |
