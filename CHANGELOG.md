# Changelog

## 1.277.1 — Two-step sign-in works right after a password change
- After changing or resetting the password, signing in with an authenticator code said "Sign in again" for hours on a computer west of UTC: SQLite gives the change time back without a timezone, and this one check read it as local time (5 hours ahead here). It now reads it as UTC, like the rest of the sign-in checks. Test: `test_two_step_sign_in_works_right_after_a_password_change` (failed before the fix).
- `DY_NEXT_DIST` makes `next build` / `next start` use another build folder (`.next-*` is ignored by git), so a test copy of the website can run beside the real one.
- **Checked:** the second full test pass, see "Second test pass (v1.277.1)" in PROJECT_STATUS.md.

## 1.277.0 — Full production test, and three fixes it found
- **The font library is filled on a new install.** It was empty until someone ran `python -m app.fontlib sync`, and the page said "No fonts match". When the list is empty, the API now downloads it in the background on start (the index only, never font files; `DY_FONTS_AUTO_INDEX=false` turns this off). Until then the page says the list is downloading, or why the download failed, instead of "no match".
- **Typing a font's name finds it first.** "Inter" was 21st of 29 matches, and "Lobster" came after "Lobster Two". Name matches now come first: exact, then starts with, then contains every word.
- **A brief server outage no longer signs you out.** If the API couldn't be reached when a page opened (a restart, for example), the website treated it as "not signed in" and went to the sign-in page. The session check now retries for about 15 seconds when the server can't be reached at all. Only a real "session expired" answer signs you out.
- `scripts/prod-check.py` now checks the refresh rule as designed: a second tab may reuse a just-exchanged cookie for 10 seconds, and a replay after that is refused and ends the whole session.
- **Checked:** see "Production test run (v1.277.0)" in PROJECT_STATUS.md.

## 1.276.6 — A second copy of each backup
- Set `DY_BACKUP_COPY_DIR` in `.env` (for example a USB stick or external drive) and the local start copies the newest backup there too, keeping the newest 5 there.
- A drive that isn't connected is reported, not an error, and the next start with it plugged in catches up.
- The copy is written under a temporary name and renamed only once complete and the right size, so a half-finished copy never looks like a backup. Unrelated files in that folder are never touched.
- **Checked:**
  - Scratch tests: no backup yet, a first copy, already up to date, pruning (unrelated file kept), a missing drive, copying into the backup folder itself, and not enough space.
  - Today's real backup copied through the start script's code matched byte for byte. A missing Z: drive showed a warning, and the start carried on.

## 1.276.5 — The local start brings Docker up itself
- If Docker Desktop isn't running, `scripts\local.ps1` starts it (detached, so closing the window doesn't stop Docker) and waits up to 2 minutes before starting the studio.
- With Docker not running, it removes the leftover `docker-secrets-engine\engine.sock` that a crash can leave behind; it makes Docker quit on every start.
- If Docker still crashes, the script shows the reason from Docker's log instead of a bare "Docker isn't running".
- **Checked:**
  - With Docker fully stopped and a stand-in leftover file, the script removed the file, started Docker in about 45 s, and started the studio containers.
  - The crash reason was read correctly from Docker's real log of tonight's crash, while normal shutdowns and older crashes were ignored.

## 1.276.4 — No error when leaving a studio with the test tone
- Leaving a studio while the test tone was on threw "Cannot close a closed AudioContext" in the browser, because Leave and the disconnect handler both stopped the tone. Stopping it twice is now harmless. Checked in the browser: join, leave, no error.

## 1.276.3 — Recording and streaming from the one-click start
- `scripts\local.ps1` only started LiveKit, so with Docker running you could join a studio but not record or go live. It now also starts egress, redis and the local test stream target.
- Full test pass on this computer:
  - 529 API tests and 378 web tests passed.
  - A real MP4 export.
  - In the studio with Docker on: joined with the test pattern, recorded 36 s into the media library (1280×720 with sound), and streamed to the local test target, which received H.264 and AAC.

## 1.276.2 — A clear message when the studio server isn't running
- Joining a studio while its live server (LiveKit) can't be reached used to say "The connection to the studio was lost. Check your network", although the network was fine. The host now sees that the studio server couldn't be reached and, on this computer, to start Docker Desktop and restart DataYade. A guest is told to ask the host.
- Found in a full test pass. Checked in the browser with Docker off.

## 1.276.1 — Spacing in the account links
- The Account, Admin and Sign out links at the bottom of the dashboard sidebar ran together ("AccountAdminSign out"). They're now spaced apart in a row that wraps when the sidebar is narrow.

## 1.276.0 — An Internal plan with no quotas
- A new plan, "Internal (no quotas)", for the people running DataYade: no limits on storage, exports, transcription, live minutes or AI use. An admin assigns it to a workspace on purpose in the admin area; being an admin doesn't grant it.
- Usage is still counted, and the monthly spend limit and the emergency stop still apply to it.
- The usage panel shows its meters as "no limit" instead of huge numbers.

## 1.275.1 — A daily backup on start
- `scripts\local.ps1` now makes a backup when it starts if the last one is a day old or more, keeps the newest 5, and reports it in its checks. It skips the backup, and says why, when the disk is too full. `-NoBackup` turns it off.

## 1.275.0 — Use it on this computer: one-click start, backup and restore
- `scripts\local.ps1` starts DataYade in production mode with one command. It:
  - builds the website only when the code changed;
  - checks FFmpeg, speech to text, AI voices, email, the secret key and Docker, and says what will and won't work;
  - starts the live studio's LiveKit server when Docker is running;
  - opens the browser.
- Ctrl+C stops everything it started. It refuses to start when port 8000 or 3000 is taken, and says by what. Logs go to `data\logs`.
- `scripts\backup.ps1` saves the database, media, fonts and recordings to a zip, safely even while DataYade is running. `scripts\restore.ps1` brings a backup back; it refuses while DataYade runs and moves the current data aside instead of deleting it.
- New guide: docs/LOCAL_USE.md, including what to change before putting DataYade online.

## 1.274.25 — Join a title with the next one
- "Join next" in a title's clip panel merges it with the next title on the same track. The result is one title with both texts, in the first title's style, running from the first's start to the second's end. It's one undo step, and it shows only when there's a later title on the track.

## 1.274.24 — Split a long title in two
- "Split in two" in a title's clip panel breaks it into two titles, one after the other. It picks a line break or sentence end near the middle when there is one, else a comma, else the space nearest the middle. The time is shared by how long each half is. It's one undo step.

## 1.274.23 — Too-fast titles marked on the timeline
- Titles that are too fast to read (over 17 characters a second) get an amber underline on the timeline, so you can spot them without selecting each one. The underline goes away once a title is long enough.

## 1.274.22 — Fix every too-fast title at once
- With a title selected, an "All N fast" button counts every title in the project that's too fast to read. One click lengthens them all, each as far as the next clip on its track, as one undo step. It says how many are still too fast for lack of room.

## 1.274.21 — Reading speed for titles
- A title's clip panel shows how many characters it has and how many a second the viewer must read. Above 17 a second it turns amber and says "too fast to read".
- "Make readable" lengthens the title to a comfortable time, stopping at the next clip on its track. It's one undo step.

## 1.274.20 — Tidy title text
- A "Tidy" button next to the case buttons cleans a title, or every selected title, in one undoable step. It:
  - trims spaces and squeezes repeated ones;
  - removes spaces before punctuation and adds a missing space after commas, semicolons and ellipses;
  - turns "..." into … and straight quotes into curly ones;
  - collapses runs of empty lines.
- Web addresses are left exactly as they are.

## 1.274.19 — Case buttons keep names and acronyms
- Sentence case and Title Case now leave alone words with capitals inside ("DataYade", "YouTube", "iPhone") and short acronyms ("API", "TV", "UK"). The exception is text that is entirely in capitals, which is converted as before.

## 1.274.18 — Change the case of titles
- A title's clip panel has case buttons: ABC (UPPERCASE), abc (lowercase), Abc. (Sentence case) and Abc Def (Title Case, with short joining words like "of" and "the" kept lower case). With several titles selected, the buttons change them all as one undo step. Titles on locked tracks are left alone.

## 1.274.17 — Find & replace in chapter markers
- Find & replace has a "Chapter markers too" box. When it's ticked, the count includes markers whose label matches, and Replace all renames them along with the titles, as one undo step. A marker is never left without a label.
- Fixed: a marker's label box in the marker list didn't update when the label changed some other way (for example on undo). It does now.

## 1.274.16 — Select every matching title
- Find & replace has "Select all N" when more than one title matches. It selects them all at once, so they can be moved, nudged, copied or deleted together like any multi-selection.

## 1.274.15 — Matching titles outlined on the timeline
- While find & replace is open, every title that matches the search gets a yellow outline on the timeline. The outlines update as you type and go away when the panel closes.

## 1.274.14 — Ctrl+F for find & replace
- Ctrl+F in the editor opens find & replace with the cursor in the Find box (it selects what's there if the panel is already open). In the Find box, Enter goes to the next matching title, Shift+Enter to the previous one, and Esc closes the panel. It's listed under Keys.

## 1.274.13 — Replace this one
- When find & replace has a matching title selected, "Replace this one" changes the matches in that title only, then jumps to the next matching title, saying how many are left. Each press is its own undo step.

## 1.274.12 — Step through find matches
- With a search in "Find & replace", ◀ and ▶ step through the matching titles in timeline order. Each step selects the title and moves the playhead to it, so it can be checked or edited in the clip panel; the steps wrap round at the ends. The find panel now sits at the top of the side panel, above the selected clip's settings.

## 1.274.11 — Find & replace in titles
- "Find & replace" next to "+ Text" searches the text of every title and subtitle. It shows how many matches are in how many titles, with "Match case" and "Whole words" options, and "Replace all" changes them in one undo step. Titles on locked tracks are left alone.

## 1.274.10 — Markers at every clip start
- A "Markers at clips…" menu under the timeline lists the tracks that have clips. Picking one adds a marker at the start of each of its clips, named after the clip: its file name, or a title's first line. A start that already has a marker is skipped. It's one undo step, and it makes chapters straight from the edit.

## 1.274.9 — Webinar chat as a spreadsheet
- A webinar card on the dashboard has "Chat (CSV)" once anyone has chatted. The file has the whole chat in order: who sent each message (with viewers' full names), whether it came from the host, the message it replied to, how many reactions it got, and whether it was removed. Blocked words show as asterisks.

## 1.274.8 — Audience questions as a spreadsheet
- A webinar card on the dashboard has "Questions (CSV)" once someone has asked a question. The file lists every question, oldest first, with who asked, its status (open, answered or hidden) and upvotes. Blocked words show as asterisks, as in the event.

## 1.274.7 — Poll results as a spreadsheet
- A webinar card on the dashboard has "Poll results (CSV)" once a poll has been put to the audience. The file lists every poll and quiz, oldest first: each answer with its votes and share of the voters, and for quizzes which answer was right and how many people got it. It holds counts only, no names.
- Fixed: in the registrations CSV, an empty cell got a stray `'` (the guard against spreadsheet formulas treated an empty value as dangerous).

## 1.274.6 — Shift markers from the playhead
- Under the marker list, "From the playhead" has ◀ 1 s, ◀ 0.1 s, 0.1 s ▶ and 1 s ▶. They move every marker at or after the playhead together, for after you insert or cut footage. An earlier shift stops just after the marker before them.

## 1.274.5 — Clear markers
- The marker list has "Clear all", which removes every marker in one step. With an In–Out range set it becomes "Clear in range" and removes only the markers inside it. Ctrl+Z brings them back.

## 1.274.4 — Move markers
- Drag a marker along the ruler to move it; a plain click still jumps to it. Each row of the marker list also has ⤓, which moves that marker to the playhead. A marker keeps its label and colour, and won't be dropped on top of another one.

## 1.274.3 — Tick volume points on the timeline
- Shift+click (or Ctrl+click) a volume point on the selected clip to tick or untick it, the same as its tick box in the clip panel. Ticked points get an orange ring on the timeline.

## 1.274.2 — Move ticked volume points together
- With volume points ticked, ◀ 0.5 s, ◀ 0.1 s, 0.1 s ▶ and 0.5 s ▶ move them all at once. A move stops short at the clip's edges and at points that aren't ticked, and the message says how far they went.

## 1.274.1 — Change several volume points at once
- In the clip panel, each volume point has a tick box, plus "Tick all". With points ticked you can set them all to one level (silent to 200%), make each 10% quieter or louder, or delete them together. Each change is one undo step.

## 1.274.0 — Review history
- Projects in the approval stage have a "Review history" button on the dashboard. It lists every step, newest first: who asked, approved, asked for changes or withdrew, which revision, and the note. Earlier notes are no longer lost when a new step replaces them.
- API: GET `/workspaces/{ws}/projects/{id}/review-history` (any member). Review steps in the activity log now record the project, the note and the revision.

## 1.273.2 — Quiz leaders on the dashboard
- Webinars with a closed quiz get a "Quiz leaders" button on the dashboard, showing the top 10 with shared places for ties, also after the event has ended. The webinar list now says how many quizzes have closed (`quizzes`).

## 1.273.1 — Quiz scores
- Viewers see their running score next to Polls on the event page ("Quiz score: 1 of 2 right"), counted over the closed quizzes.
- The studio's poll panel shows "Quiz leaders": the top 10 by right answers, with shared places for ties.
- API: the viewer's polls reply carries `score`; GET `/workspaces/{ws}/webinars/{id}/quiz-scores` (editors) returns the leaderboard.

## 1.273.0 — Quiz polls
- When making a poll in the studio, the ✓ next to an answer marks it right (one, or several when viewers can pick more than one), which makes the poll a quiz.
- While it's open nobody sees the answer. Once the host closes it, viewers see the right answer marked and "You got it right!" or "Not this time: the answer was …". The host's panel shows how many got it right, and the on-screen banner of a closed quiz puts ✓ after the answer.
- API: polls take `correct`, also changeable with PATCH. Replies carry `quiz`, plus `correct` with `got_it` for viewers once closed and `right` for the host. Migration 0052.

## 1.272.2 — Cancelled registrations are counted
- Each webinar on the dashboard now shows how many people cancelled ("· 1 cancelled"), next to registered and waiting. Only the number is kept: who cancelled is still deleted with their registration. Not shown on the public page.

## 1.272.1 — The word filter covers audience questions
- A webinar's blocked words are now masked in audience questions as well as the chat: for viewers, in the host's panel and so on screen when a question is shown, and in questions asked before the word was added. The dashboard button is now called "Word filter".

## 1.272.0 — Reactions on webinar chat messages
- Viewers and the host can react to a chat message with 👍 ❤️ 😂 🎉 or 👀 (☺+ opens the picker). Each emoji used shows as a chip with its count, highlighted when it's yours; tapping the chip takes yours off.
- Counts reach other open pages with the next chat refresh (every 3 s), including on messages they already have.
- API: POST `/events/{slug}/chat/{id}/react` (viewer, with the token) and `/workspaces/{ws}/webinars/{id}/chat/{mid}/react` (host side). Chat lists now carry `reactions` for the newest 200 messages. Migration 0050.

## 1.271.0 — Exports can need approval
- Owners and admins can tick "Exports need approval" on the dashboard. A project then exports only once it has been approved as it is now; an edit after approval needs a new approval.
- Project cards show "🔒 Needs approval to export" until then. An export started anyway is refused with a message saying what to do ("Ask for review…" or "edited after it was approved…").
- API: `require_approval` in workspace settings; a render returns 409 while it applies. Migration 0049.

## 1.270.1 — Plan a webinar from the calendar
- Each day from today on has a + in the calendar, shown on hover. It opens a short form above the grid: title, start time (10:00, or the next whole hour today), length and studio. Schedule makes the webinar on that day, and the Webinars list behind the calendar shows it straight away.

## 1.270.0 — Move a webinar on the calendar
- In the dashboard calendar, drag a scheduled webinar onto another day. A bar asks "Move … from Sat, Dec 26, 3:30 PM to Mon, Dec 28, 3:30 PM?", and Move saves it, keeping the time of day.
- Reminder emails then go out for the new time, as when the time is changed in the Webinars section.
- Live and past webinars, broadcasts, past days and the same day are refused. Only editors can drag.

## 1.269.1 — Replies in webinar chat
- Each chat message on the event page has a Reply button, and so does the host's audience chat in the studio. A reply shows a short quote of the message it answers ("↪ Sam (host): Welcome! Questions…"), and a "Replying to …" line with ✕ sits above the box while you write.
- If the host hides the original, viewers see "a removed message" in the quote instead, and nobody can reply to it any more.
- API: chat posts take `reply_to`; messages return `reply_to` with the quote. Migration 0048.

## 1.269.0 — Webinar chat word filter
- Each webinar on the dashboard has a "Chat word filter": words or phrases, separated by commas. In the chat they show as asterisks for everyone (viewers, the host and the studio panel), as whole words in any letter case.
- The filter applies to messages already sent too, and the stored messages are unchanged, so emptying the list brings them back.
- API: `WebinarPatch.chat_words`; webinars return `chat_words`. Migration 0047.

## 1.268.0 — Polls with more than one answer
- A webinar poll can let viewers pick every answer that applies: tick "Viewers can pick more than one answer" when writing it in the studio.
- On the event page such a poll says "pick any". Tapping an answer adds it and tapping again takes it off (at least one stays picked). Percentages are of the people who voted, so they can add up to more than 100. The stream banner reads "Poll (pick any): …".
- API: `PollIn.multi`; a vote sends `options` (a list) for such a poll. Polls return `multi` and `my_votes`. Migration 0046.

## 1.267.0 — Folders inside folders
- A "/" in a folder name puts it inside another folder: "Clients / Acme" is Acme inside Clients, up to 4 levels. This works for projects and media.
- Folder buttons show the top level. Choosing a folder that holds others adds a row of its subfolders ("In Clients: Acme, Zed"), and a › marks folders that have subfolders. A folder lists what is in its subfolders too.
- Renaming a folder moves its subfolders along. Changing the path ("Old clients / Acme") moves the folder into another one, and an empty name lifts the subfolders up a level.
- The dashboard's project folders now use the same buttons as the media folders.

## 1.266.0 — Template previews
- Each template card on the dashboard, and the "Start from" starter picker, shows a small preview. It has the frame's shape (vertical, wide or square) and the titles on screen at the first title's moment, in their colours and places. Below that is a strip with each track's clips and the markers.
- API: `GET /starters` also returns each starter's `document`.

## 1.265.1 — Your caption style keeps the shadow's angle
- "Save as my caption style" on a title now keeps a shadow set to fall at any angle, so captions made with "My style" get the same shadow. Styles saved earlier still work.

## 1.265.0 — A title's shadow can fall at any angle
- The title panel's "Falls" menu has "at any angle", with a 0–359° slider (0° right, 90° down, 180° left, 270° up). The shadow reaches as far as the diagonal directions do, so 45° lands exactly where "down and right" does. It works for sharp and soft shadows, titles and captions, in the preview and the export.
- API: `TextSpec.shadow_angle`.

## 1.264.0 — Choose which notifications you get
- The bell has a Settings view with a switch per kind: finished exports, studio recordings, transcripts, AI pictures, voices and clean-ups, review requests and answers, webinar sign-ups, and broadcasts that stopped on their own. A kind you turn off stops arriving, in every workspace, but anything that failed still comes through.
- API: GET/PUT /notifications/settings. Database: `users.notify_off` (migration 0045).

## 1.263.2 — Clickable links in chat
- Web addresses in the webinar chat (viewer and host side) and the studio chat are now links that open in a new tab. Only http(s) and "www." addresses become links: `javascript:` and other kinds stay plain text. Punctuation that ends the sentence isn't part of the link, and very long addresses are shortened on screen.

## 1.263.1 — Renames and uploads in the activity history
- The workspace activity history now lists project renames ("renamed project “Draft” to “Launch video”") and file uploads ("uploaded the file “logo.png”"). Uploads also appear under the "Files, transcripts and AI" filter.

## 1.263.0 — Filter and search the activity history
- The workspace Activity panel has a kind menu (projects; files, transcripts and AI; members; studios; live, recordings and webinars; brand kits), a person menu and a search box. Every search word must match who did it, their email or what happened. The search covers the entries loaded so far, and the panel says how many of them match.
- Activity entries that showed as codes now read as words: AI voiceovers, sound clean-ups and pictures, studio templates, recording pause and resume, and the workspace intro and outro.
- API: `kind` and `actor` on GET /workspaces/{id}/activity; each entry's `actor` now carries the member's `id`.

## 1.262.0 — An album / series name in exported files
- The export bar's "Album / series" box, next to "Artist / show", writes the album tag into exported files: the podcast or series an episode belongs to. Like the artist, it's remembered with your account for the next export.
- API: `album` on POST /projects/{id}/render.

## 1.261.4 — A range button on each marker
- Each marker in the markers list has a ⇥ button. It sets In and Out to that marker's chapter, up to the next marker or the end, without moving the playhead.

## 1.261.3 — Shift+X sets the range to a chapter
- Shift+X sets the In and Out marks to the section the playhead is in: from the marker before it, or the start, to the next marker, or the end. Then Export range, Cut range, the sound dip or "Copy as chapters" work on that one chapter. It's listed in the Keys panel.

## 1.261.2 — Dip several clips at once
- With several clips selected, the group panel has "Dip the In–Out part" too. It lowers every selected media clip's sound between the In and Out marks; titles and clips that don't play in that stretch are skipped, and the message says how many changed.

## 1.261.1 — Dip a clip's sound between In and Out
- In the clip panel's Volume points, "Dip the In–Out part" lowers the selected clip's sound between the In and Out marks, to silent or 10–70%, with 0.3 s ramps either side. It's for talking over music, or hiding a cough in a guest's track. The points it adds can be changed or deleted like any others, and Undo removes them.

## 1.261.0 — Thumbnails can zoom in on part of the frame
- The thumbnail panel has a Zoom slider (1–4×). Once zoomed in, ↔ and ↕ sliders choose which part stays, for a face or a detail. The title and subtitle are drawn afterwards, so they stay sharp and where you put them.
- API: `zoom`, `zoom_x` and `zoom_y` on POST /projects/{id}/thumbnail.

## 1.260.4 — Your caption style keeps the shadow's softness, direction and strength
- "Save as my caption style" now also keeps how soft the shadow is, which way it falls and how solid it is. A style saved before this still works, with the usual down-right 75% shadow.

## 1.260.3 — A caption style of your own
- On any title, "Save as my caption style" keeps its look in your account. The captions panel then offers "My style (saved from a title)", already chosen. New captions take that look, on any of your projects and computers.
- It covers size, colour, position, box (colour and see-through-ness), outline, shadow distance and colour, and font. Glow, 3D and gradients aren't carried.

## 1.260.2 — Each silence can leave its own pause
- In the silence list, each ticked pause has a small choice: "as above" (the shared amount), cut all, or leave 0.2 / 0.4 / 0.8 s. You can keep a longer beat before a big point and cut the rest tight. The remove button's total follows.

## 1.260.1 — Chapter lists follow the In/Out range
- With an In and Out mark set, "Copy as chapters" lists only the markers inside that part, timed from its start. That matches the chapters a range export writes, so the list fits the clip you post. With no range it covers the whole timeline, as before.

## 1.260.0 — Gradient titles at any angle
- Next to the gradient's direction buttons, "∠ Any angle" shows a 0–359° slider. It uses CSS's degrees: 0 runs bottom to top, 90 left to right, 180 top to bottom. The preview and the export match.
- Timeline: `text.gradient_angle` (none, or 0–359). It wins over `gradient_dir` unless the gradient runs out from the middle. The other direction buttons clear it. Templates reset it.

## 1.259.0 — Drop shadows can fall any way, at any strength
- With a title's or caption's shadow on, "Falls" picks down and right (as before), down and left, up and right, up and left, down or up. "Strength" goes from 10% to solid; 75% is the old look.
- This works for sharp and soft shadows, on plain titles and on captions that highlight the spoken word. The preview matches.
- Timeline: `text.shadow_dir` and `text.shadow_opacity` (0.1–1, default 0.75). "Apply this look to every title" and templates carry them.

## 1.258.2 — The fade at audio cuts can be longer
- A "Cuts" menu next to the export loudness: no click (12 ms), soft (50 ms) or gentle (150 ms). It sets how softly the sound changes where one clip cuts straight to another. It is saved with the project and used by the export.
- Timeline: `join_fade` (0.005–0.25 s, default 0.012).

## 1.258.1 — The fill-frame pan can start and stop smoothly
- "Smooth start and stop" eases the pan in and out, with the same smooth curve as keyframes, instead of a steady speed.
- Timeline: `fx.focus_ease`.

## 1.258.0 — Fill frame can pan across the clip
- With "Fill frame", tick "Pan to another focus by the end" and choose an end focus. The kept part of the picture moves there at a steady speed across the clip, a slow pan often called a Ken Burns effect. The preview and the export match.
- Timeline: `fx.focus_x_end` and `fx.focus_y_end` (0–1, or none for a still focus).

## 1.257.1 — The speed ramp remembers its curve and "All tracks follow"
- The speed ramp keeps its curve (even, ease, change late or early) and its "All tracks follow" choice between visits, on your account. The number of steps still depends on the clip, so it isn't kept.
- Docs: five known-issue entries still said settings were "remembered per browser". They follow the account since v1.251.0 and now say so.

## 1.257.0 — Thumbnail outline and shadow in any colour
- The thumbnail text's outline or shadow can be any colour (for example yellow text with a red outline). The colour is remembered with the panel's other choices.
- API: `edge_color` (`#rrggbb`, default black) on POST /workspaces/{ws}/projects/{id}/thumbnail.

## 1.256.1 — The thumbnail maker remembers your choices
- The thumbnail panel keeps its text position, side, look, colours, font, bold and size between visits, on your account like the editor's other preferences. The title and subtitle text are not kept.

## 1.256.0 — Thumbnail text with an outline or a shadow
- Thumbnail text can stand out with a thick black outline or a soft shadow instead of the dark box ("Text look").
- API: `look` (`box`, `outline` or `shadow`) on POST /workspaces/{ws}/projects/{id}/thumbnail.

## 1.255.0 — Thumbnail text on the left or right
- The thumbnail maker's text can line up on the left or the right as well as in the centre, with the lines aligned to that side.
- API: `side` (`center`, `left` or `right`) on POST /workspaces/{ws}/projects/{id}/thumbnail.

## 1.254.0 — Overshoot a little or a lot
- A keyframe's move can overshoot a little (about 5% past the target), as before (about 10%) or a lot (about 20%), in the editor preview and the export. This works for clip moves and title turns.
- Fixed: a project whose keyframes were saved with only some settings (possible through the API) made the editor page fail when the clip was selected. The editor now fills the left-out settings as the server does.
- Timeline: keyframe `curve` also takes `back_small` and `back_big`.

## 1.253.0 — Tint the blurred backdrop
- With "Whole picture over a blurred copy", the copy behind the picture can be tinted a colour, from 5% to 100% strength ("no tint" takes it off). The preview shows it too.
- Timeline: `fx.bg_tint` (`#rrggbb` or empty) and `fx.bg_tint_amount` (0–1, default 0.3).

## 1.252.0 — Thumbnail subtitles can have their own colour
- The thumbnail maker's subtitle can be a different colour from the title. A "Subtitle" colour picker appears once you type a subtitle; "same as title" goes back to one colour.
- API: `subtitle_color` on POST /workspaces/{ws}/projects/{id}/thumbnail (`#rrggbb`, or empty for the title's colour).

## 1.251.1 — The dashboard's choices follow your account too
- The dashboard's project sort, media filter and media sort now follow your account, as the editor's preferences do.
- Fixed: changing a setting on the dashboard or in the silence panel reset the remembered caption style to "classic". Those pages don't know the list of caption styles, so the saved one now stays as it is, and the captions panel still checks it.

## 1.251.0 — Editor preferences follow your account
- The editor's preferences now follow your account to any browser or computer you sign in on. These are snapping and its distance, zoom, timeline follow, chapters, loudness, artist name, cutting all tracks, and the media filter and sort. The account starts with this browser's set the first time the editor opens.
- New: `GET` and `PUT /auth/me/editor-prefs`, and a user column `editor_prefs` (migration 0044). The data export includes it.
- Docs: the known issues no longer say admins get no email when the budget is passed. They're emailed at 50%, 80% and 100%.

## 1.250.3 — Smoother speed ramps
- Speed ramps can use 40 steps on clips of 8 s or more, for the smoothest change.
- Fixed: a ramp given an impossible number of steps (0, a fraction or none) used to set the whole clip to a wild speed (4×). It's now refused.

## 1.250.2 — Markers in any colour
- Each marker in the list has a colour swatch beside its colour menu: click it to pick any colour. A colour that isn't one of the five names shows as "Custom" in the menu, and the marker's flag on the ruler takes it.

## 1.250.1 — How quiet a voice still ducks the music
- Music set to "Lower under speech" now has a "When" choice: "Even a soft voice", "A normal voice" (as before) or "Only a loud voice". It's heard in the export. The preview still dips whenever anything else plays.

## 1.250.0 — How far music ducks
- Music set to "Lower under speech" now has a "How far" choice: Light (about half as far, never more than 9.5 dB), Usual (as before) or Deep (twice as far). The preview's dip follows the choice approximately.

## 1.249.2 — Darker blurred backdrop
- A Backdrop darkness slider (0–90%) dims the blurred copy behind the picture, so the picture stands out. The blur slider's number is now a whole number (it showed "8.00").

## 1.249.1 — Adjustable backdrop blur
- With "Whole picture over a blurred copy", a Backdrop blur slider (0–100) sets how blurred the copy behind the picture is. 40 is the old fixed look, so existing projects don't change, and 0 gives a sharp, enlarged copy.

## 1.249.0 — Other tracks can follow a speed ramp
- An "All tracks follow" box under the speed ramp moves later clips on the other unlocked tracks by as much as the ramped clip grows or shrinks, so titles, music and overlays stay in step. If a clip on another track runs across the ramped clip's end, a faster ramp is refused with a note, because the later clips would overlap it.

## 1.248.0 — Speed ramps that change late or early
- A speed ramp can now change late (hold the speed, then go) or early (go, then hold), as well as evenly or eased in and out. These use the same curves as keyframe moves.

## 1.247.0 — Boxed spoken-word captions keep their effects
- A caption that highlights the spoken word and has a background box now keeps its glow, 3D sides and soft shadow in the export, drawn over the box as the preview shows. Only line spacing is still dropped under a box, and the panel's note now says just that.

## 1.246.0 — Coloured, soft shadows
- A title's or caption's drop shadow can have any colour and a softness (0–30). The panel shows both once the shadow is on. The preview and the export match, captions that highlight the spoken word included. Shadows are now 75% solid in the preview too, as in the export.
- The known issues no longer say thumbnail titles wrap by estimated widths: they've measured the chosen font since thumbnail fonts were added.

## 1.245.0 — Spoken-word captions move sideways and turn
- Captions that highlight the spoken word can now be dragged or slid left and right, and turned: a fixed angle, the turn handle on the preview, or angle keyframes with their move shapes. Their glow, 3D sides and spaced lines turn with them. The preview and the export match.

## 1.244.0 — Keyframe move shapes
- Each keyframe can choose how it moves on to the next: Steady, Smooth, Speed up, Slow down or Overshoot (goes about 10% past, then settles back). It works for clip keyframes (position, size, opacity) and a title's turn keyframes, in the preview and the export. The "Ease" tick boxes became a "Move" choice; projects that used Ease read as Smooth.

## 1.243.0 — Line spacing on spoken-word captions
- Captions that highlight the spoken word now keep their line spacing in the export, like the preview. With a box they don't, and the panel's note now names every effect a box turns off.

## 1.242.0 — 3D spoken-word captions
- Captions that highlight the spoken word now get their 3D sides in the export, shading included, like the preview already showed. A box covers them, and the panel says so.

## 1.241.0 — Glowing spoken-word captions
- Captions that highlight the spoken word now glow in the export too, outer colour included, like the preview already showed. Before, the export left their glow out. With a box on, the box covers the glow, and the panel says so.

## 1.240.0 — Two-colour glow
- A glowing title can have an **outer colour**: a wider halo in a second colour under the glow ("+ Outer colour" under Glow colour). A new **Neon duo** look uses it: white letters, a pale pink glow and a purple halo. The preview and the export match.

## 1.239.0 — Drag pictures and video on the preview
- Select a video or picture clip, then drag it on the preview to move it across the frame. Its group, or the other selected clips, come along: titles shift with it, and audio stays put. Shift keeps the move straight across or up and down. A clip that already moves keeps its motion, shifted.

## 1.238.0 — Burst: words pop in
- A new title entrance, **Burst** (✺), like Canva's: the words pop in one after another, each growing from its middle past full size and settling. A boxed title's box comes in piece by piece with its words. The preview and the export match.

## 1.237.0 — Groups move together on the preview
- Dragging a grouped title on the preview now moves the group's video and pictures with it, by the same amount, so the layout holds. A clip that already moves keeps its motion, shifted. The group's audio is left alone.

## 1.236.0 — Group any clips
- Ctrl+G (or "Group N clips" in the panel) now groups video, audio and picture clips too, with titles or on their own. A click on any of them picks up the set, which moves together on the timeline. Alt-click picks one, and Ctrl+Shift+G ungroups.

## 1.235.0 — Shaded 3D titles
- A new **3D shade** slider under a 3D title's depth darkens the sides towards the back, for a deeper look. 0% keeps one flat colour, as before. The preview and the export draw the same shades.
- Corrected the known issues: font uploads are on the font library page opened from the dashboard too, not only in the editor's picker.

## 1.234.0 — Tab stays in the font details panel
- With a font's details open, Tab and Shift+Tab now go round the panel's own buttons and links, never out to the page behind.

## 1.233.0 — Font details panel behaves like a panel
- Opening a font's details in the font library now dims the page behind it and stops it scrolling. A click on the dimmed page closes the details, and so does Esc.
- In the editor's font picker, Esc now closes the details first and keeps the picker open; a second Esc closes the picker. Focus goes back to the font you opened.

## 1.232.0 — Radial gradients on titles
- Gradient titles can now run **out from the middle** (◎ in the panel). The first colour sits in the middle of the title and the last at its corners, in the preview and in the export.

## 1.231.0 — Boxes rise with their words
- In the preview, a boxed title that rises word by word now brings its box in piece by piece. Each word's part of the box rises and fades with it, as in the export. Before, the whole box was there from the start.

## 1.230.0 — Boxes fade in with their letters
- In the preview, a boxed title that fades in or out letter by letter now fades its box with the letters, line by line, as the export does. Before, the box was there all along. Gradient titles fade the same way.
- The letters' timing in the preview now follows the export's even spread across each line, so wide and narrow letters fade at the same moments in both.

## 1.229.0 — Thumbnails taken mid-transition show the right frame
- A thumbnail taken while something is coming in or going out (a wipe, slide, fade, typewriter…) now shows it exactly as it is at that moment, as the editor does. Before, it showed the transition restarted, so a title half wiped in was missing. The same goes for titles that loop, turn on keyframes or highlight spoken words.
- These thumbnails take a little longer: the video is rendered from the start up to that moment.

## 1.228.0 — Thumbnails in your title fonts
- The thumbnail maker has a font picker and a Bold button for its title and subtitle. It offers the same families as titles, plus any library or uploaded font the project's titles use, so a thumbnail can match the video's look.
- Long thumbnail titles wrap using the chosen font's real letter widths, so a wide font like Arial Black still stays inside the picture.

## 1.227.0 — Soft wipe edges in the preview
- In the preview, wipes (straight, colour band and circle, on titles and on video) now have the export's soft edge. It fades over 1.5% of the distance the wipe crosses, instead of a hard cut. A colour band is soft on both sides.

## 1.226.0 — Gradient titles keep their gradient while words rise and letters fade
- In the preview, a gradient title that comes in word by word ("Rise word by word") or letter by letter now shows its gradient on every moving word and fading letter, each carrying its own part of the one gradient, as the export does. Before, it showed in its plain colour until it had arrived.

## 1.225.0 — Gradient titles keep their gradient while they wipe
- In the preview, a gradient title that wipes in or out (a plain wipe, a colour-band wipe or a circle) now shows its gradient through the wipe, as the export does. Before, it showed in its plain colour until the wipe ended.

## 1.224.0 — Group and ungroup titles
- **Select two or more titles and press Ctrl+G (or "Group titles" in the panel)** to make them one group. A click on any of them, in the preview or on the timeline, picks them all up, as a template's layers do. Alt-click picks out one.
- **Ctrl+Shift+G (or "Ungroup")** breaks a group up, a template's layers included.
- Restyling a title with a template never removes titles you grouped with it yourself; only the layers an earlier template added are replaced.
- Grouping a template's layer with other titles joins them to that template's set, under its title.

## 1.223.0 — A template's layers stay one group
- **Clicking any part of a lower third or other layered template, in the preview or on the timeline, picks up the whole set**: the title and all its layers. Drag to move them together.
  - Click again to pick out the one you clicked; click a third time to change its words.
  - Alt-click picks out one layer straight away.
  - This works whenever the layers came from a template (since v1.217.0 they remember their title), not only right after adding them.

## 1.222.0 — Template cards show the box you'll get
- The text template gallery's cards now draw boxes the way the editor and the export do: the letters' real height plus the padding, one box round several lines. A card's box is the shape the title will have.

## 1.221.0 — Title boxes in the preview are the export's size
- **A title's box now looks the same size in the editor as in the exported video**, to within a few pixels.
  - The preview measures how tall the letters really are in the title's font and sizes the box as the export does: the letters plus the padding.
  - A title of several lines gets one box round all its lines, as in the export, instead of a strip behind each line.
  - Automatic padding is now a quarter of the size at the sides in both.
- Gradient titles with a box spread their gradient over all their lines in the preview too.

## 1.220.0 — Gradients on titles of several lines look the same in the preview
- On a gradient title of two or more lines, the preview now spreads the gradient over the whole block, as the export does. Before, each line got its own gradient (top to bottom), or carried on from where the line before ended (left to right).

## 1.219.0 — Gradient titles can run across or diagonally
- A gradient title can now run **top to bottom** (as before), **left to right** or **diagonally** (top left to bottom right). Pick it with the arrows under the gradient's colours in the title panel.
- The export lays the gradient out exactly as the preview does, including CSS's rule for the diagonal (both other corners sit on the middle colour).

## 1.218.0 — Titles look the same in the preview as in the export, even when saved by hand
- A title saved without some of its settings (by a script, the API or an older version) now opens with the same defaults the export uses: on a box, 72 px, white, at the bottom.
  - Before, the preview showed such a title with no box while the export put it on one.
  - Settings that are there are kept as they are.

## 1.217.0 — Try one template after another on a title
- **Restyling a title again replaces the layers the last template gave it**, so you can try Executive, then Broadcast, then Atelier and end up with only Atelier's lines.
  - Each layer a template adds now remembers its title, and the project saves that.
  - Layers you copied, or made yourself, are left alone.
  - Copying a whole lower third (title and layers together) gives a copy whose layers belong to the copied title.

## 1.216.0 — Restyle a title with a whole template, layers included
- **Restyling a selected title with a multi-layer template now adds the template's other layers round it** (a role line, a small label or a gold rule). They come with sample words for you to change, and all of them start selected.
  - The title keeps its words, timing and turn. The layers sit where the restyled title sits, each on a text track of its own, and end with it.
  - Restyling a subtitle line, or every subtitle on a track, still changes only the look.
- Layers now take their place from where the main title actually sits, in the editor and on the gallery cards.

## 1.215.0 — Spoken-word captions come in and go out
- **Captions that light up each word as it's spoken can now animate, in the preview and the export.**
  - Coming in: fade, slide (any way), pop, stomp, bounce, neon flicker or blur.
  - Going out: fade, slide, zoom, neon flicker or blur.
  - The panel offers only these for such captions. A caption that already had another style (typewriter, a wipe) fades instead.
  - They still don't turn or move while they show.
- The subtitle templates "Karaoke gold" and "Creator bold" now pop in, and "Glow" fades in and out.

## 1.214.0 — A template's layers stay together
- **Adding a template with several layers (a name and role, a label, a rule) now selects all of them.** You can move them along the timeline, duplicate them or delete them as one.
- **Dragging one of several selected titles on the preview moves them all together.** The title under the pointer snaps as usual, and the others move by exactly the same amount, so a lower third keeps its spacing. This works for any titles you select together, not only templates.
- A click on one of them, without dragging, selects just that title, so you can still change one layer on its own.

## 1.213.0 — Natural, human-sounding AI voices (Kokoro), picked by what they're for
- **27 natural-sounding US and UK voices (Kokoro) now work on an ordinary PC, with no graphics card needed.** They are far less robotic than the accent voices. They run on this computer through sherpa-onnx's own program; nothing is sent anywhere.
  - Each voice has a name and a short description, for example "Fenrir: strong and deep, with drive" or "George: rich, older British; a documentary voice".
- **New "Good for" choice in the AI voice window:** Motivation, Stories and narration, Calm and soothing, Ads and promos, or Tutorials and explainers. It narrows the voices to those that suit the use and sets a fitting pace, for example 0.95× for motivation.
- **Scripts are read properly:**
  - Numbers, money, percentages, ordinals, years and times are said as words ("100%" is "one hundred percent", "$4.99" is "four dollars and ninety-nine cents", "7:30am" is "seven thirty a m").
  - Curly quotes, dashes and accented letters no longer get garbled.
  - Abbreviations in capitals are spelt out ("CEO").
  - Names the voice doesn't know (Nkechi, Oluwaseun, Kwame) get a pronunciation from their spelling instead of being skipped.
- `scripts/setup-voices.ps1` has a new step 4 that downloads Kokoro (about 384 MB) and checks each file's SHA-256.

## 1.212.0 — Text templates, with letter spacing, alignment and coloured boxes
- **New "Templates" button next to "+ Text".** It opens a gallery of 35 ready-made, styled titles in six groups: Titles, Lower thirds, Subtitles, Quotes & intros, Social and Glow. Each card shows the template's look and how it comes in and goes out.
  - With nothing selected, a click adds the template at the playhead.
  - With a title selected, the template restyles it and keeps its words and timing. With a subtitle selected, you can restyle every subtitle on its track at once.
  - Many templates have 2 or 3 layers, for example a name with a role underneath, a small label above a headline, or a thin gold rule. Each layer is its own title on its own text track. It comes in a moment after the one before, and they all go out together.
  - The look is quiet and classic: ivory, gold and navy; wide-spaced capitals; serif and sans pairings; thin rules.
- **Three new title settings, in the preview and the export:**
  - Letter spacing (0 to 100).
  - Line up left, centre or right. A left-aligned title keeps its left edge where you put it, and every line of a two-line title starts at the same place.
  - A box with its own colour, solidness and padding. The padding can be set by hand or left on Auto.
- **Fixed:** in the export, the coloured band of the "Colour wipe" entrance could stay on screen after the wipe as a full-height bar. It is now limited to the title.

## 1.211.0 — Change a title's words right on the preview
- **Click a selected title again, or double-click any title, to change its words where they are.** The words open selected, in the title's own font and size, so you can type straight over them.
  - Ctrl+Enter, or clicking anywhere else, keeps the new words as one undo step. Escape throws the change away. Enter starts a new line.
  - Dragging a title still moves it: the words open only on a click that doesn't move.

## 1.210.0 — Resize titles by their corners
- **A selected title has a small square on each corner of its box.** Drag one away from the title to make it bigger, or towards it to make it smaller. The title grows or shrinks about its centre, turned titles too, and the corner shows the size ("Size 146").
  - It changes the title's font size (8 to 400), as one undo step.
- The Size slider now goes up to 400, the same as the server.

## 1.209.0 — Move titles anywhere: sideways too; a box that fits the text
- **Drag a title in any direction**, not only up and down. It can go anywhere from 3% to 97% across and down the picture, turned and spinning titles included. It snaps back to the middle within 1.5%, and holding Shift keeps it straight across or straight up and down.
  - A "Sideways" slider in the title panel does the same, with Reset.
  - The export puts still, moving and turned titles at the same spot.
  - Spoken-word captions still only move up and down.
- **A selected title's dashed box fits its words**, instead of running across the whole picture, and you grab the title by its words.
- **The preview keeps the picture's shape.** In a narrow window it used to grow taller than the picture, with black bars above and below, and titles were placed against that taller box, so they looked higher or lower than in the export.

## 1.208.0 — Letters that fade in one by one; drag any title anywhere up or down
- **"Letter by letter (fade)"** is a new way for titles to come in and to go out: the letters fade in one after another in reading order, each over 30% of the time, the last finishing at the end. Going out, the first letters leave first.
  - Choose it under Transitions and animation → Comes in or Goes out. Coming in, it starts at 1.5 s.
  - It shows as ᵃ on the timeline.
- **Drag any title anywhere from the top to the bottom of the picture**, turned and spinning titles included.
  - Before, a title could only move half the picture's height from its top, middle or bottom line, so a top title stopped a little below the middle.
  - Now a title switches to the nearest line when it has to, which looks the same. It snaps onto a line within 1.5%.
  - While dragging, the corner shows where it is ("Bottom, up 6%"); while turning, the angle ("Angle 45°").

## 1.207.0 — Titles that blur into and out of focus
- **"Blur (into focus)"** is a new way for titles to come in, and **"Blur (out of focus)"** a new way to go out. The title starts soft (blurred by a quarter of its font size), fades in and sharpens, slowing as it gets sharp; going out is the same backwards.
  - Choose them under Transitions and animation → Comes in or Goes out. They start at 1 s.
  - They show as ◌ on the timeline.
  - The preview uses the export's curve: CSS blur in the editor, a gaussian blur in the export whose strength changes every frame.

## 1.206.0 — Titles that rise in word by word
- **"Rise word by word"** is a new way for titles to come in (Canva's "Ascend"): each word comes up from a little below its place and fades in, one after another, overlapping, until the last word lands at the end of the "Comes in" time.
  - Choose it under Transitions and animation → Comes in. It starts at 1.5 s, like the other word and letter styles.
  - It shows as ⇡ on the timeline.
  - The preview and the export use the same timing: each word takes 40% of the time and rises 0.6 of the font size, slowing as it lands.

## 1.205.0 — AI voice in many English accents
- **Pick an accent in the AI voice window**, then a voice in it:
  - American, Canadian, English (southern England, northern England, Manchester, Cumbria), Scottish, Welsh, Irish, Northern Irish, Australian, New Zealand, South African and Indian; 42 voices, women and men.
  - The 11 Kokoro voices (US and UK) stay, listed under American and English (UK).
  - Everything is made on this PC by Piper (a free, MIT-licensed voice program); nothing is sent anywhere. A voiceover takes a second or two.
  - Under the voice it says whose recordings it learned from and their licence (for example "VCTK, CC BY 4.0"). The licence is also saved with the finished file.
- **English spoken by people whose first language is Arabic, Mandarin, Hindi, Korean, Spanish or Vietnamese** (L2-ARCTIC) is there too, but its recordings are for non-commercial use only, so it stays hidden unless `DY_VOICE_NONCOMMERCIAL=true` is set. It is marked "Non-commercial use only" when shown.
- `scripts/setup-voices.ps1` downloads Piper and the voices on another PC, and checks each file.
- **Subtitles on accented English:** Whisper base.en was tested on 23 accents. About 1% of words were wrong for native and regional accents, and about 7% for second-language speakers.
  - Captions whose words fall mostly in silence are now dropped. Whisper sometimes made up a closing sentence after the speech ended ("And that's it for the next one.").
- **A voiceover in a project with no audio track** now gets one. Before, it said "No unlocked track" and wasn't placed. The same applies to dropping audio or video into a project without that kind of track. Locked tracks are still left alone.

## 1.204.0 — Canva-style transitions and text animation, turning titles
The features missing after comparing DataYade with Canva (see docs/CANVA_COMPARISON.md).
- **New wipes for video clips and titles** (Comes in / Goes out):
  - line wipes (left, right, up, down);
  - a circle wipe;
  - colour wipes, where a band of colour sweeps across with the clip behind it; the band's colour is chosen with "Wipe colour". On a title this is Canva's "Block" look.
- **New ways for titles to come in:**
  - Line by line;
  - Stomp (slams down from 2.5 times its size);
  - Bounce (drops in from above and bounces);
  - Tumble (rolls in from the left, upside down to upright);
  - Neon flicker.
  - Tumble and Neon flicker can also be used to go out.
- **While showing:** Breathe (gently grows and shrinks), Sway (rocks side to side) or Float (bobs up and down), for as long as the title is on screen.
- **Turn titles:**
  - an Angle slider and number (−180° to 180°), and Reset;
  - a round handle above the selected title in the preview: drag to turn it, hold Shift for 15° steps;
  - **angle keyframes** ("◆ Angle keyframe here"): each with its own angle (up to ±3600°, so it can spin round several times) and an ease option. They show as ◆ on the timeline.
  - The whole title turns about its centre, with its box, glow, 3D sides and gradient, and stays in its place on the frame.
- The preview uses the export's curves for every new style.

## 1.203.0 — Transitions you can find, shorter title slides
- **Transitions are at the top of the clip panel:** an outlined "Transitions" section (video) or "Transitions and animation" section (titles), right under the clip's start and length.
  - "Comes in" and "Goes out" each have a style with an icon and a time slider. "None (cut)" turns one off.
  - "Crossfade with previous clip" sits here too.
  - Audio clips keep their plain fade sliders.
- **Markers on the timeline:** a clip with a transition shows its icon at that end (◐ fade, ← → ↑ ↓ slides, ⤢ zoom/pop, ⌨ typewriter, ¶ word by word). The selected clip shows a dashed **+** at an end without one. Clicking a marker opens the clip's Transitions section.
- **Shorter title slides:** titles slide a quarter of the frame and fade as they go, so they show from the first moment. Video clips still slide all the way.

## 1.202.0 — Transitions for video and titles, title animations
- **Video transitions:** each clip can come in and go out with a fade, a slide (left, right, up, down) or a zoom (pops in from 60%, grows to 130% as it leaves), over its fade-in and fade-out times. Choose them under "Comes in" and "Goes out" in the clip panel.
- **Title animations:** a new Animation section on titles.
  - Comes in: fade, slide (4 directions), pop, typewriter (letter by letter) or word by word.
  - Goes out: fade, slide or zoom.
  - Each has its own time. The whole title moves together: its box, glow, 3D sides and gradient.
- The preview uses the export's exact curves and timings, including which letters have been typed.

## 1.201.0 — Upload your own fonts
- **Upload fonts:** a workspace can add its own TTF, OTF and WOFF files, from "Your fonts" in the editor's font picker or on the Font library screen. Bold and italic files of the same font join one entry, using the name inside the font file.
- **Checks before a font is kept:**
  - it must be a real, undamaged single font (WOFF is unpacked first, with its sizes checked);
  - fonts whose own licence setting forbids embedding are refused;
  - WOFF2, font collections and other files get a clear message.
- **Private to the workspace:** other workspaces can't list, open or export with its fonts, and the files have unguessable names. Up to 40 font files per workspace, 25 MB each.
- Delete a font from "Your fonts". Deleting a workspace deletes its fonts.

## 1.200.0 — Gradient titles: chrome, gold, sunset
- **Gradient fill:** 2–4 colours running from the top of the letters to the bottom. The outline, shadow and box keep their own colours. In the title panel, **+** adds a colour and **None** removes the gradient.
- New ready-made looks: Chrome, Gold and Sunset. "No effects" also removes the gradient.
- The preview and the export spread the colours the same way. "Apply this look to all titles" copies the gradient too.

## 1.199.0 — Title effects: 3D extrusion, glow and neon, line spacing
- **3D extrusion:** depth (0–60), side colour and direction (down-right, down-left, up-right, up-left, down, up), drawn as solid sides under the letters.
- **Glow:** a soft halo in any colour (0–60), drawn under the letters. Neon is a bright glow around pale letters.
- **Line spacing** for titles with more than one line.
- Ready-made looks in the title panel: Neon, Neon pink, 3D, Retro 3D, No effects.
- The preview draws the same 3D steps and glow size as the export. "Apply this look to all titles" copies the effects too.

## 1.198.0 — Font library, phase 2: the Font Library screen and the editor's picker
- New **Font library** screen (link on the dashboard):
  - search all 2,048 fonts as you type, and filter by the 11 class groups and their classes, kind, commercial use, variable, multilingual and favourites;
  - sort by most used, recently used by you, A–Z or newest;
  - your own preview text and size, grid or list;
  - compare up to four fonts;
  - a details panel per font with every style, the licence, copyright line, languages and classes.
- Previews download each font only when it scrolls into view, and each file only once.
- In the editor, the title's font menu has **Browse the font library…**, which opens the same library with a **Use** button on each font. The title shows in that font in the preview (bold and italic from the font's real files) and in the export.
- A note says when a library font has no real bold or italic, or is a variable font, which exports at its regular weight.

## 1.197.0 — Font library, phase 1: the catalogue
- An index of Google Fonts' open-licence families (2,048 families, 3,796 styles, 600 variable), each with its licence (OFL 2,001, Apache 2.0 42, UFL 5), designer, copyright line, languages, styles and source address.
- Every family is sorted into the typography classes from the brief: 159 classes in groups A–K, 140 for typefaces and 19 for effects (neon, chrome, 3D and so on, which are drawn as effects, not sold as fonts). Every family is in at least one class, and every typeface class has fonts.
- Font files are downloaded only when a preview or an export needs one, checked to be a real font file first, and kept.
- New API: search (every word must match name, designer, class, style tag or language), filters (class, category, commercial use, variable, multilingual, script, installed, favourites), sorting (popular, recently used, A–Z, newest), favourites, "used" counts, the class list with counts, one family's licence details, and font files for previews.
- Titles can use a library family: the export downloads its file the first time and draws it.
- The web app's security policy now allows fonts from the API.
- `python -m app.fontlib sync` downloads the index (about 37 s); `python -m app.fontlib reclassify` re-sorts it offline.

## 1.196.0 — Title fonts, export percentage, exports that survive a restart
- Titles can use 27 fonts (classic serif, modern sans, bold display, handwriting, typewriter), with bold and italic, in the preview and the export.
- The export bar shows the percentage and roughly how long is left.
- After a server restart, waiting exports stay queued and a running one starts again by itself (once).

## 1.195.0 — Production test run
- Ran a production-level test (docs/PRODUCTION_TEST_REPORT.md) and added `scripts/prod-check.py` to repeat it.
- The API's interactive docs and route map are no longer served in production.

## 1.194.0 — Webinar reaction totals that last
- Webinar reaction totals are kept in the database (they survive restarts) and show in the dashboard's attendance line.

## 1.193.0 — Longer reversed clips
- Reverse clips with up to 10 minutes of source (was 10 seconds).
- Fixed: the editor no longer crashes on a project whose clips were saved without a speed.

## 1.192.0 — Broadcast history search and dates
- Search past broadcasts by studio, destination, platform, who started them or the error, pick a range of days, and see how many match and their time on air.

## 1.191.0 — MP3 cover art and artist name
- MP3 exports can carry cover art (an image from the library) and an artist / show name.

## 1.190.0 — Export loudness target
- Level an export to a loudness standard: Podcast (-16 LUFS), YouTube / social (-14 LUFS) or TV broadcast (-23 LUFS), next to Export in the editor.

## 1.189.0 — AI voiceover at the playhead
- "+ Voiceover" in the editor: an AI voice reads a script and the clip goes on an audio track at the playhead when it's ready; a selected title's words start the script.

## 1.188.0 — AI features in the system check
- The account page's "This computer" check lists the AI features (graphics card, pictures, voice, clean-up, GPU speech to text) and whether each is ready, with the reason when not.
- The captions check says whether speech to text runs on the CPU or the NVIDIA GPU.

## 1.187.0 — AI voice, voice clean-up and GPU speech to text
- AI voice on the dashboard: turn a script into a voiceover (Kokoro, 11 English voices) in the media library.
- Clean up voice in the editor: a new copy of a recording with background noise and room echo removed (DeepFilterNet).
- Speech to text uses an NVIDIA GPU when there is one; the GPU setup script downloads the more accurate medium.en model.
- All three are set up by `scripts/setup-gpu.ps1` on the GPU PC; not yet run with the real models.

## 1.186.0 — AI pictures (for a PC with an NVIDIA GPU)
- New AI pictures window on the dashboard: describe a picture and it's made on the server's graphics card with Stable Diffusion 1.5, then saved to the media library.
- `scripts/setup-gpu.ps1` and `docs/GPU_PC_SETUP.md` set it up on the GPU PC. Not yet run on a real GPU.

## 1.185.0 — Broadcast notifications, and the bell everywhere
- You get a notification when a broadcast stops on its own (it failed, or the month's minutes ran out).
- The notification bell is now in the editor and the studio too; there, notifications open in a new tab.

## 1.184.0 — Older broadcasts and filters
- The Broadcasts window can show older broadcasts (50 at a time) and filter by studio or to the ones that failed.

## 1.183.0 — Rundown steps that move on by themselves
- A rundown step with a planned length can move on to the next step by itself when its time is up; only one screen makes the move.

## 1.182.0 — Timers follow the server's clock
- Countdowns, clips on the stream, the rundown clock and the event page's countdown now use the server's time, so a computer whose clock is wrong no longer starts things early or late.

## 1.181.0 — Rundown timings and notes
- Rundown steps can have a planned length and private notes; during the show a clock shows time on the step and the show, and how far behind or ahead of plan you are.

## 1.180.0 — New studio from a template
- On the dashboard, a new studio can start from a studio template, with its scenes, rundown and custom layout already in place.

## 1.179.0 — Studio templates
- Save a studio's scenes, rundown and custom layout as a workspace template and load them into another studio in one click.

## 1.178.0 — Custom layouts
- Design your own studio layout: drag and size boxes for people and a shared screen (four starting points), use it on the stream, keep it in scenes, or switch to it by typing "custom layout".

## 1.177.0 — Pause and resume recording
- Pause a studio recording and resume it later; the library gets one file without the paused part, and paused time isn't counted as cost.

## 1.176.0 — Rundown
- Write the show's steps ahead in the studio (each a line of director commands, checked as you type) and run them in order with Next. The place is shared with co-hosts and survives a reload. Saved scenes no longer replay a clip.

## 1.175.0 — Clips on the live stream
- Play the intro, outro or any video/audio file from the library on the live stream and recording, with its sound; it ends by itself. The director understands "roll the intro" and "stop clip".

## 1.174.0 — Intro and outro clips
- Pick a workspace intro and outro (up to 60 s each) and add both to any project in one click; everything else moves later, and one Undo takes them back.

## 1.173.0 — Typed production director
- Run the studio stage with typed commands ("focus on Alice; lower third Alice Smith, Host"), chained, with undo. Rule-based, no AI cost.

## 1.172.0 — QR code for two-step sign-in
- The two-step sign-in setup shows a QR code for authenticator apps; the typed key is still there.

## 1.171.0 — Sign-up by emailed link
- Sign-up gives the same answer for every address and creates the account only when the emailed link is opened, so it no longer reveals who has an account.

## 1.170.0 — QR codes
- Show a QR code with a label on the live stream, and get QR codes for guest links and webinar pages (PNG or SVG).

## 1.169.0 — Title and description ideas
- The Captions panel suggests titles, a description and hashtags for a recording or a highlight, written from what was said, with copy buttons.

## 1.168.0 — Approval stage
- Projects can be sent for review: editors ask, owners and admins approve or ask for changes, and both sides get a notification. The dashboard shows where each project stands.

## 1.167.0 — Project types
- Projects are Video or Audio: pick one when creating, filter by it on the dashboard and change it later. Audio projects export MP3 by default.

## 1.166.0 — Notifications
- A bell on the dashboard tells you when exports, recordings and transcripts finish or fail, and when someone signs up for your webinar.

## 1.165.0 — Calendar
- A month calendar on the dashboard shows webinars (linked to their pages) and broadcasts, with what's coming up next.

## 1.164.0 — Broadcast history
- The dashboard lists a workspace's broadcasts: when, how long, where to and how each ended, with this month's time on air.

## 1.163.0 — Activity history
- Owners and admins can see a workspace's activity (projects, files, members, studios, broadcasts, recordings) from the dashboard.

## 1.162.0 — Confirm admin changes
- Admin changes (plans, workspace plans, spending guard) now ask for the password and 2FA code again, good for 10 minutes.

## 1.161.0 — Trash warnings
- Workspace owners and admins get an email 3 days before trashed projects are deleted for good.

## 1.160.0 — Reactions for the host
- The studio's Audience chat panel shows how viewers are reacting, with recent bursts highlighted.

## 1.159.0 — Cancellation emails
- Cancelling a webinar registration (or waiting-list place) now sends a confirmation email with a link to register again.

## 1.158.0 — Banner fix
- A poll on screen no longer overwrites an audience question the host puts in the banner after it.

## 1.157.0 — Calendar links
- Webinar pages and confirmation emails offer one-click Google, Outlook.com and Microsoft 365 calendar links.

## 1.156.0 — Waveform fix
- Fixed waveforms occasionally failing to save on Windows when the editor was reading them at the same moment.

## 1.155.0 — Reactions
- Live webinar viewers can send emoji reactions that float up over the picture for everyone watching.

## 1.154.0 — Webinar chat
- Registered viewers can chat during a live webinar; the host can reply and hide messages from the studio.

## 1.153.0 — Waiting list
- Full webinars take sign-ups onto a waiting list; people move up automatically, with an email, when a seat frees.

## 1.152.0 — Cancel a registration
- People can cancel their webinar registration from the event page; their details, questions and votes are deleted.
- Links to events that don't exist return a 404 page.

## 1.151.0 — Replay email
- After a webinar ends and its replay is set, everyone registered gets an email with their link to the replay.

## 1.150.0 — Webinar polls
- Hosts can run multiple-choice polls during a webinar; viewers vote on the event page and see the results.
- A poll's results can be shown in the stream's banner.

## 1.149.0 — Webinar attendance
- Hosts see how many people came live and for how long on average, replay views and minutes, and how many are watching now.
- The registrations list and CSV show minutes watched per person.

## 1.148.0 — Event link previews
- Shared webinar links show the event's title, time, description and a generated picture in chats and social posts.
- Event pages are kept out of search engines.

## 1.147.0 — Local times in webinar emails
- Webinar confirmation and reminder emails show the start time in each person's own time zone, not UTC.

## 1.146.0 — Webinar reminders
- Registrants get reminder emails a day before and about 15 minutes before, with their personal link.
- Hosts can turn reminders off for a webinar.

## 1.145.0 — Webinar questions
- Webinar viewers can ask questions and upvote them from the event page.
- Hosts can mark questions answered, hide them, or show one in the stream banner.
- The studio's Scenes panel keeps stage changes made elsewhere.

## 1.144.0 — Webinars
- Schedule a webinar on a studio and share its public event page.
- People register with name and email, then watch the live stage from the page.
- Ending the webinar sends viewers out, and a replay from the library plays afterwards.
- Hosts see the registrations list and can download it as a CSV.

## 1.143.0 — Highlight finder
- "Find highlights" suggests stand-alone 15-60 s moments from a transcript, with reasons.
- One click turns a highlight into a vertical short or a clip, with short captions that fit.
- The editor preview now sizes text the same as the export on vertical and 4K canvases.

## 1.142.0 — Auto-director
- "Follow the speaker": the studio cuts to whoever is talking, without flicker.
- "Test tone" microphone option for trying a studio without a microphone.

## 1.141.0 — Local recording survives a reload
- After a reload or closed tab, the server saves what had arrived and recording carries on in a new file; Edit together keeps a person's pieces on one track.
- Fixed: joining a studio while local recording was already on didn't record you.
- Fixed: the disk sweep could delete a long local recording while it was still arriving.

## 1.140.0 — Edit a local take together
- "Edit together" opens a local recording take as one project with everyone side by side and lined up.
- Fixed: a local file finishing at the same moment as another could be left unlinked from its take.

## 1.139.0 — Local recording
- "Record everyone locally": each person's browser records their own camera and microphone and uploads it as it goes; files land in the media library.

## 1.138.0 — Brand kits
- Save a studio's colours, logo and pictures as a workspace brand kit and apply it to any studio in one step.

## 1.137.0 — Studio backgrounds, overlays and countdown
- Background image and full-frame overlay from the media library.
- "Starting soon" countdown over the whole picture (1–15 minutes).
- Ended streams no longer show an old destination warning.

## 1.136.0 — Go live fixes
- One failing destination no longer stops the stream to the others; the panel names the one not reached.
- A stream stopped because the PC ran out of CPU is explained instead of retried.
- "Service unreachable" errors say how to start the live output service.

## 1.135.0 — Scene management
- Rename, duplicate and reorder saved studio scenes; the order sets the number keys.
- Saving under an existing name updates that scene in place.

## 1.134.0 — Studio waiting room and co-hosts
- Per-studio waiting room: guests wait until a host or co-host lets them in or turns them away.
- Co-host links: co-hosts skip the waiting room, can admit and remove guests, and can run the stage and scenes.

## 1.133.0 — Studio device controls
- Microphone test with a level meter, speaker choice, noise suppression / echo cancellation / automatic gain switches, and mirrored self-view.
- Device choices are remembered per browser; unplugged devices fall back to the default.

## 1.132.0 — Recording retention
- Workspace owners can choose to delete studio recordings after 7–365 days (default: keep); recordings used in a project are kept.
- Workspace settings update only the fields sent.

## 1.131.0 — Desktop notifications
- The desktop app shows a Windows notification when an export finishes or fails.
- `lib/native.ts` bridge (no-op on the web); only the local web app may call the two native commands.
- The desktop app waits for real HTTP answers before showing DataYade.

## 1.130.0 — Desktop shell (Windows)
- New `apps/desktop` (Tauri 2): a native DataYade window that starts or reuses the local API and web app and stops what it started on exit.
- Rust and the Tauri CLI installed (owner approved).

## 1.129.0 — Export queue priority
- Queued exports run in plan priority order (admin-editable), oldest first within a priority.
- The editor shows how many exports are ahead of yours.

## 1.128.0 — Spending alerts
- Admins are emailed once a month as the expected cost crosses 50%, 80% and 100% of the budget (configurable).
- Admin page: the thresholds, alerts sent this month, and a Check now button.

## 1.127.0 — Export limits
- Each plan has a longest export (admin-editable); longer exports are refused before a job is created.
- A running export that takes more than 6× its length (10 min to 4 h) is stopped and marked failed, not charged.
- Limits added to the defaults are filled into existing plans on start-up.

## 1.126.0 — Per-unit costs
- Admin cost dashboard: cost per registered user, per active user, per export, per recording minute and per rate unit this month.
- Each workspace's usage-driven cost: a most-expensive table and a Cost column in the workspace list.

## 1.125.0 — Spending guard
- New heavy work (exports, transcription, broadcasts, recordings) pauses once the month's projected cost passes the budget; admins can switch the limit off.
- Admin emergency stop: ends broadcasts, stops recordings, cancels exports and queued transcriptions, and refuses new ones until resumed.

## 1.124.0 — Hardware compatibility check
- "This computer" on the account page: processor, memory, disk, graphics, FFmpeg and working hardware encoders, captions and live readiness, and where processing can run.
- Exports also try AMD's hardware encoder; "Check again" picks up new drivers without a restart.
- Desktop architecture and installation plans.

## 1.123.0 — Mobile groundwork
- Native apps can sign in with the refresh token kept in the OS keychain (`X-DY-Client: native`); browsers can't use that mode.
- The API contract is published to `packages/api-contract/openapi.json` and checked by a test.
- Mobile architecture and deployment plans.

## Docs — local-first deployment plan
- Rewrote LOCAL_DEVELOPMENT; added BETA_DEPLOYMENT, PRODUCTION_MIGRATION and a README; the ten infrastructure rules tracked in CLOUD_ARCHITECTURE.

## Docs — cloud cost and scaling plan
- Added CLOUD_ARCHITECTURE, CLOUD_COST_MODEL, SCALING_STRATEGY, DEPLOYMENT_GUIDE and RESOURCE_USAGE_MODEL; cost controls first in the roadmap.

## Docs — Phase 0 documents for the master build prompt
- Added PRD, ARCHITECTURE, DATABASE_SCHEMA, FEATURE_PARITY, PRODUCT_DIFFERENTIATION, TECHNICAL_RISKS and TESTING_STRATEGY; rewrote DEVELOPMENT_ROADMAP against phases 0-10.
## 1.122.0 — Spoken-word highlight for full-line captions
## 1.121.0 — Change a caption's spoken-word highlight after adding it
## 1.120.0 — Captions highlight the word being spoken
## Unreleased — docs: why one failing live destination restarts the whole stream (per-destination reconnect tried, not shipped)
## 1.119.0 — Live reconnects wait between attempts; silent output failures caught
## 1.118.0 — A dropped live stream reconnects by itself
## 1.117.0 — Search the transcript word list
## 1.116.0 — The transcript word list follows the playhead
## 1.115.0 — Cut single words from the transcript
## 1.114.0 — Word-by-word captions follow your corrections
## 1.113.0 — Latecomers see recent studio chat
## 1.112.0 — Word-by-word captions
## 1.111.0 — Transcript and silence cuts can keep every track in sync
## 1.110.0 — The timeline scrolls up and down while dragging
## 1.109.0 — Choose the editor's snap distance
## 1.108.0 — Switch studio scenes with the number keys
## 1.107.0 — Saved studio scenes show a thumbnail
## 1.106.0 — The studio poll survives a host reload
## 1.105.0 — The studio host keeps chat settings and Q&A across a reload
## 1.104.0 — Blocked words in studio chat
## 1.103.0 — Chat slow mode in the studio
## 1.102.0 — The preview plays clips above 100% volume
## 1.101.1 — Fades and volume stay put on enhanced clips in the preview
## 1.101.0 — Hear Enhance audio in the preview
## 1.100.0 — Remove the green-screen colour cast
## 1.99.0 — Detect the green-screen colour from the frame
## 1.98.0 — Green screen in the editor preview
## 1.97.0 — The preview draws every visible video layer
## 1.96.0 — Muting a guest's chat also stops their questions
## 1.95.0 — The studio says why you were disconnected
## 1.94.0 — Q&A with upvotes in the studio
## 1.93.0 — The host can delete chat messages and mute guests
## 1.92.0 — Live polls in the studio
## 1.91.0 — The preview mixes every audio track, with ducking
## 1.90.0 — Cost dashboard on the admin page
## 1.89.0 — Admin page for plans and workspaces
## 1.88.0 — Chat in the live studio
## 1.87.0 — Starter templates (vertical short, YouTube, podcast, square)
## 1.86.0 — Project templates (save as template, start a project from one)
## 1.85.0 — Choose a thumbnail size (YouTube, Full HD, vertical, square, 4:5)
## 1.84.0 — Centred timeline follow mode
## 1.83.0 — Paste a chapter list as markers
## 1.82.0 — Copy markers as a YouTube chapter list
## 1.81.0 — Silence settings remembered between visits
## 1.80.0 — Leave a short pause when removing silences
## 1.79.0 — Review silences one by one before removing them
## 1.78.0 — Long thumbnail titles wrap and shrink to fit
- Fix: multi-line burned-in text no longer shows blank lines between lines on Windows, and its lines are centred.
## 1.77.0 — Eased keyframes (slow start and stop), in preview and export
- Fix: deleting media or an account no longer fails on Windows while a background job still has the file open.
## 1.76.0 — One undo per file drop; drop files on the dashboard's media library
## 1.75.0 — Drop files from the computer onto the timeline or media panel
## 1.74.0 — Drag media from the panel onto the timeline or a folder
## 1.73.0 — Exports are named and tagged after the project
## 1.72.0 — Copy clips in one project and paste them into another (same workspace)
## 1.71.0 — Media folders on the dashboard and in the editor's media panel
## 1.70.0 — Range exports open only the clips the range needs (about 30× faster on long timelines)
## 1.69.0 — Drag projects onto folders; the chosen folder is remembered
## 1.68.0 — Project folders: file, filter and rename on the dashboard
## 1.67.0 — Atomic storage quota: parallel and chunked uploads cannot overbook it
## 1.66.0 — Drag titles up or down on the preview
## 1.65.0 — Nudge titles up or down in the editor (preview matches export)
## 1.64.0 — Thumbnail subtitle line, text position and colour
## 1.63.0 — Waveforms built in the background (202 while pending), faster peak maths
## 1.62.0 — Preview copies: visible state, retry, startup recovery, recordings included
## 1.61.0 — Usage history (six months) and this month by member
## 1.60.0 — Server checks live streams every 30 s (ends over-limit streams with no one watching)
## 1.59.0 — Live broadcast minutes metered and limited
## 1.58.0 — Monthly usage: transcription minutes metered and limited, usage bars on the dashboard
## 1.57.0 — Timeline auto-scrolls while dragging near its edge
## 1.56.0 — Drag, add and remove volume points on the timeline; first-point level fix
## 1.55.0 — Volume points drawn on timeline clips
## 1.54.0 — Markers as chapters in MP3 exports
## 1.53.0 — Media filter can no longer hide everything with no way back; empty lists explain themselves
## 1.52.0 — Rename/remove a tag everywhere; tag files from the editor
## 1.51.0 — Caption status badges in the media lists; no 404 for missing transcripts
## 1.50.0 — Disk sweep for orphaned files and a cache size cap; stale known issues corrected
## 1.49.0 — Media tags (migration 0011), tag search and #tag filtering
## Docs — feature register brought up to date with evidence (no code change)
## 1.48.0 — Group ducking for selected audio clips
## 1.47.0 — Follow switch, remembered Follow/Chapters/filter, media sorting
## 1.46.0 — Chapters switch per MP4 export
## 1.45.0 — Marker colours
## 1.44.0 — Markers become MP4 chapters; clips snap to markers
## 1.43.0 — Timeline markers (M, jump with , and .)
## 1.42.0 — Keyboard shortcuts list (?) and Empty trash
## 1.41.0 — Project trash: delete is restorable for 30 days (migration 0010)
## 1.40.0 — Dashboard sort and media filter are remembered
## 1.39.0 — Media search and kind filter in the editor and on the dashboard
## 1.38.0 — Project search and sorting on the dashboard
## 1.37.0 — Timeline follows the playhead during playback
## 1.36.0 — Editor remembers snap, zoom and caption style
## 1.35.0 — Snap guide line, snap on/off (N) and group-aware snapping
## 1.34.0 — Shift+drag box selection on the timeline
## 1.33.0 — Group fades and Enhance audio for several selected clips
## 1.32.0 — Text outline and drop shadow for titles and captions, two new caption presets
## 1.31.0 — Group settings: volume, mute, speed, picture fit and copy effects for several selected clips
## 1.30.0 — Group split (S) and split-all-tracks (Shift+S)
## 1.29.0 — Group copy, paste and duplicate for multi-selected clips
## 1.28.0 — Speed ramp: ease in/out curve and a 20-step option
## 1.27.0 — Sound while shuttling forward; fix: playing from exactly 0:00 could stop at once
## 1.26.0 — In/Out marks are saved with the project
## 1.25.0 — Blurred-background fit now shows in the editor preview
## 1.24.0 — Speed ramp: ease a clip's speed up or down across 10 pieces
## 1.23.0 — In/Out marks, play/loop/export/cut a range, J/K/L shuttle; fix: late-starting audio no longer cut short
## 1.22.0 — Multi-select: Shift/Ctrl+click, Ctrl+A, group move and delete
## 1.21.0 — Smooth audio joins: a 12 ms de-click fade at every audio cut
## 1.20.0 — Caption style presets and 'apply this look to the whole track'
## 1.19.0 — Blurred-background fit for clips whose shape differs from the canvas
## 1.18.0 — Fill frame (cover) with focus control and Fill all; thumbnails follow the project's shape
## 1.17.0 — Editor shortcuts: copy/paste clips, frame stepping, Home/End, trim to playhead; fixes volume envelope on end-trim
## 1.16.0 — Dashboard project management: rename, duplicate, delete
## 1.15.0 — Audio-only export (MP3 / WAV) from the timeline mix
## 1.14.0 — Volume keyframes: per-clip volume envelope (rises, dips, fades) in preview and export
## 1.13.0 — Chroma key (green screen) effect with strength and edge softness
## 1.12.0 — Thumbnail maker: a still of the composed timeline at the playhead, optional title, saved to the library
## 1.11.0 — Resumable chunked uploads for large files, with progress and automatic retry
## 1.10.0 — Auto-ducking: music dips under speech on export
## 1.9.0 — Enhance audio: per-clip rumble filter, noise reduction and loudness normalisation on export
## 1.8.0 — Word-level timings and one-click filler-word removal (um, uh)
## 1.7.0 — Remove silences: find and cut dead air from a clip in one click
## 1.6.0 — Edit by transcript: select captions and cut those moments from the clip
## 1.5.1 — Account page: change password (with 2FA code when enabled)
## 1.5.0 — Auto-captions: opt-in workspace setting that transcribes new uploads and recordings in the background
## 1.4.0 — Two-step sign-in (TOTP + recovery codes) and verified email change; 2FA required for destructive account actions
## 1.3.0 — Captions: local Whisper transcription, editable captions, SRT/VTT export, one-click captions on the timeline
## 1.2.0 — Recording and replay: record the scene picture to the media library, REC badge for everyone, one-click project in the editor
## 1.1.0 — Privacy and deletion: data export, account and team deletion that erases files, daily retention purge, profile edit, /account and /privacy pages
## 1.0.0 — Scenes and overlays: custom stream layout page, backstage, logo/lower third/banner, saved scenes, screen sharing, live scene changes on air (verified against a local RTMP receiver)
## 0.9.0 — Phase 1 hardening: Alembic migrations, rotating refresh-token sessions, lockout/rate limits, email verification + password reset, workspace invitations and roles, CSP/security headers
## 0.8.0 — Live output: LiveKit Egress to RTMP, encrypted stream-key destinations, Go live panel (verified against a local RTMP receiver)
## 0.7.0 — Live studio spike: self-hosted LiveKit, studios, guest invite links, host/guest room UI (verified with two browser participants)
## 0.6.0 — Effects, crop/rotate/flip, keyframes, reverse, freeze frame; stacked crossfade preview; filtergraph via file (Windows command-length fix)
## 0.5.0 — Fades/crossfade, ripple delete, track lock/hide, autosave, preview proxies; fixed re-export crash, stuck jobs, clip stacking order, SQLite contention
## 0.4.0 — Thumbnails, waveforms, text clips (editor + renderer)
## 0.3.0 — Editor UI v0 (timeline, preview, export), scoped media tokens
## 0.2.0 — Phase 2 backend: ffprobe, timeline schema, FFmpeg renderer, render jobs
## 0.1.0 — 2026-12-17
- Phase 0 docs; Phase 1 foundation (API + web dashboard). See PROJECT_STATUS.md.
