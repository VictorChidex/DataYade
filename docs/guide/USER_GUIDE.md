# Using DataYade: a step-by-step guide

The screenshots in this folder were taken on a local copy of DataYade (v1.196.0) with a test account.

## Starting DataYade on this PC

1. Start the API, from `apps/api`:
   `.venv\Scripts\python -m uvicorn app.main:app --port 8000`
   (set `$env:DY_MAIL_BACKEND="console"` first if you don't want real emails sent).
2. Start the web app, from `apps/web`: `npx next start -p 3000`, after a `npx next build`.
3. Open **http://localhost:3000** in your browser.

## 1. Sign in or register

![Sign-in page](01-sign-in.jpg)

- **Have an account:** enter your email and password, then **Sign in**.
- **New here:** choose **Need an account? Register**. Passwords need 10 or more characters. Confirm your email from the link that's sent to you.
- **Forgot your password?** sends a reset link.

## 2. The dashboard

![Dashboard](02-dashboard.jpg)

**Left side:**
- the workspace picker;
- your plan's usage (storage, exports, transcription and live minutes);
- usage history, activity, broadcast history, AI pictures, AI voice and the calendar;
- the auto-transcribe option;
- **Account** (two-step sign-in, your sessions, deleting your data) and **Sign out**.

**Main area, from the top:**
- **Projects:** name a new project, pick a template (or Blank) and Video or Audio, then **Create**. Each project card has Rename, Duplicate, Save as template, Move to folder, Ask for review, Make audio and Delete.
- **Templates:** start a project from a saved one.
- **Search projects**, and sort them.

## 3. Upload your media

![Media library](03-media-library.jpg)

- Scroll down to **Media library**.
- Drag files onto it, or use **Choose File**. Big uploads resume if they're interrupted.
- Filter by kind, search, sort, and give files **Folders** and **Tags**.
- **Trash**, above it, holds deleted projects for 30 days. Use **Restore** to bring one back.

## 4. Make a project and open the editor

![New project on the dashboard](04-new-project.jpg)

Type a name, click **Create**, then click the project's card (**open editor →**).

![Empty editor](05-empty-editor.jpg)

**The editor:**
- **Left:** your media.
- **Middle:** the preview, with Play and the time.
- **Right:** the settings of whichever clip is selected.
- **Bottom:** the timeline, with video (V), audio (A) and text (T) tracks.

**Toolbar:**
- Undo/Redo;
- **+ Text**, **+ Voiceover**;
- Split, Duplicate, Delete, Ripple;
- the size and shape (16:9, 9:16, 1:1, 4:5);
- Fill all, Thumbnail;
- the export format and loudness, and **Export**.

Press **?** for every keyboard shortcut.

## 5. Add a clip and a title

![Clip and title](06-clip-and-title.jpg)

1. Click a file's **+** in the media list to put it on the timeline at the playhead.
2. Click **+ Text** to add a title, then set it up in the panel on the right:
   - the words;
   - **font** (27 fonts, grouped as classic serif, modern sans, bold display, handwriting and typewriter);
   - **B**/**I** for bold and italic;
   - size and colour;
   - position (top, middle, bottom, or drag it on the preview);
   - background box, outline and shadow.
3. **Other things you can do here:**
   - drag the clip edges to trim them;
   - **Split** at the playhead;
   - select an audio clip to transcribe it into captions;
   - edit the transcript to cut the video, or remove silences and filler words.

Changes save by themselves ("Saved" at the top right).

## 6. Export

![Exporting](07-exporting.png)

- Pick **MP4 video** (or MP3/WAV for audio), and optionally a loudness target, then click **Export**.
- The bar shows the percentage and the time left. You can keep working while it runs; **Cancel** stops it.
- An export carries on by itself if the server restarts.

![Export done](08-export-done.jpg)

When it says **Export done: 100%**, click **Download render**. The file is also added to your media library.

To export only part of the timeline, press **I** at the start and **O** at the end first.

## 7. Live studios and webinars

![Studios and webinars](09-studios-and-webinars.jpg)

Further down the dashboard:
- **Team:** create a team workspace to invite people.
- **Live studios:** name one, optionally pick a studio template, then **Create studio**. Click a studio to enter it.
- **Webinars:** pick a studio, a date and a length, then **Schedule webinar**. You get a public sign-up page with reminders, a replay and attendance stats.

![Pre-broadcast check](10-studio-check.jpg)

Before you enter, choose your camera, microphone and speakers. **Test microphone** checks the mic.

![Live studio](11-live-studio.jpg)

**Inside the studio:**
- **Top bar:** mic and camera on/off, **Share screen**, **Invite guest** (a link; guests need no account), **Leave**.
- **Right panel:**
  - chat (with slow mode and blocked words);
  - polls and Q&A;
  - the waiting room and co-host links;
  - **Go live** to your destinations (add YouTube, Facebook or any RTMP address with **+ Add destination**);
  - **Record** (the mixed show goes to your media library);
  - **Local recording** (a high-quality copy of each person).
- **Further down:** scenes and layouts, overlays, banners, QR codes, the countdown, the rundown, the auto-director, and the typed director.

## Where things go

- **Exports and recordings:** your media library.
- **Notifications:** the bell at the top left, when an export finishes or a review comes in.
- **Settings for your account:** **Account**, at the bottom left of the dashboard.
