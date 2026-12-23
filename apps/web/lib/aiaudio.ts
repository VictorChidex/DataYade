// AI audio: wording helpers for GET /workspaces/{id}/ai-audio (voice from text, voice clean-up).
export type AudioJob = { id: string; kind: "voice" | "clean"; text: string; voice: string; speed: number; source_id: string;
  status: "queued" | "running" | "ready" | "failed"; error: string; asset_id: string; seconds: number; result_seconds: number; created_at: string };
export type AiAudioStatus = {
  voice: { ready: boolean; reason: string; licence: string; voices: Voice[]; used_seconds: number; limit_minutes: number; max_text: number };
  clean: { ready: boolean; reason: string; max_minutes: number };
  jobs: AudioJob[];
};

/** A voice the server can speak with, and its English accent. Non-commercial voices are only listed when the server allows them. */
export type Voice = { id: string; label: string; accent?: string; gender?: string; licence?: string; noncommercial?: boolean;
  about?: string; good_for?: string[] };

/** What a voiceover is for. A voice lists the uses it suits (`good_for`, from the server); `speed` is a starting pace for it. */
export const VOICE_USES = [
  { key: "motivation", label: "Motivation", speed: 0.95 },
  { key: "story", label: "Stories and narration", speed: 0.95 },
  { key: "calm", label: "Calm and soothing", speed: 0.9 },
  { key: "ads", label: "Ads and promos", speed: 1.05 },
  { key: "explainer", label: "Tutorials and explainers", speed: 1 },
] as const;
export type VoiceUse = (typeof VOICE_USES)[number]["key"];

/** The voices that suit a use ("" = every voice), best first: the server lists them in order of quality. */
export const voicesFor = (vs: Voice[], use: string) => (use ? vs.filter(v => v.good_for?.includes(use)) : vs);

const ACCENT_ORDER = ["American", "Canadian", "English (UK)", "English (southern England)", "English (northern England)", "English (Manchester)",
  "English (Cumbria)", "Scottish", "Welsh", "Irish", "Northern Irish", "Australian", "New Zealand", "South African", "Indian"];

/** Voices grouped by accent, in a familiar order (then any others, such as English spoken by people whose first
 * language is another, alphabetically). */
export function accentGroups(vs: Voice[]): { accent: string; voices: Voice[] }[] {
  const m = new Map<string, Voice[]>();
  for (const v of vs) { const a = v.accent || "Other"; m.set(a, [...(m.get(a) ?? []), v]); }
  const rank = (a: string) => { const i = ACCENT_ORDER.indexOf(a); return i < 0 ? 100 : i; };
  return [...m].sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b)).map(([accent, voices]) => ({ accent, voices }));
}

/** Rough length of a script read aloud (same rate the server checks with: 15 characters a second at speed 1). */
export const estimateSeconds = (text: string, speed: number) => text.split(/\s+/).join(" ").trim().length / 15 / (speed || 1);

/** "About 1 min 20 s" / "About 12 s". */
export function aboutText(sec: number): string {
  const s = Math.max(1, Math.round(sec));
  return s < 60 ? `About ${s} s` : `About ${Math.floor(s / 60)} min${s % 60 ? ` ${s % 60} s` : ""}`;
}

/** "3.5 of 10 minutes used this month". */
export function voiceAllowance(usedSec: number, limitMin: number): string {
  if (limitMin <= 0) return "Your plan doesn't include AI voice";
  const used = Math.round(usedSec / 6) / 10;
  return `${used} of ${limitMin} minute${limitMin === 1 ? "" : "s"} used this month`;
}

/** Why the Make voiceover button is off, or "". */
export function voiceBlocked(s: AiAudioStatus | null, text: string, speed: number): string {
  if (!s) return "Loading…";
  if (!s.voice.ready) return s.voice.reason || "AI voice isn't set up on this computer";
  if (text.trim().length < 2) return "Write what should be said first";
  if (text.length > s.voice.max_text) return `Up to ${s.voice.max_text} characters at a time`;
  if (s.voice.used_seconds + estimateSeconds(text, speed) > s.voice.limit_minutes * 60) return "Not enough AI voice minutes left this month";
  return "";
}

/** Whether a library file can be cleaned up: it has sound and isn't too long. */
export function canClean(a: { media_type: string; meta?: { has_audio?: boolean; duration?: number } }, maxMinutes = 120): boolean {
  return (a.media_type === "audio" || (a.media_type === "video" && !!a.meta?.has_audio)) && (a.meta?.duration ?? 0) <= maxMinutes * 60;
}

export const audioBusy = (jobs: AudioJob[]) => jobs.some(j => j.status === "queued" || j.status === "running");

/** Wait for an AI audio job to finish: asks `get` every `everyMs` (up to `tries` times) and returns the finished job,
 * or null if it is still going at the end. `sleep` is passed in so tests don't wait. */
export async function waitForJob(get: () => Promise<{ status: string; error: string; asset_id?: string }>,
  { everyMs = 3000, tries = 1200, sleep = (ms: number) => new Promise<void>(r => setTimeout(r, ms)) } = {}) {
  for (let i = 0; i < tries; i++) {
    await sleep(everyMs);
    const j = await get();
    if (j.status === "ready" || j.status === "failed") return j;
  }
  return null;
}

/** The text to start a voiceover with in the editor: the selected title's words, if a title is selected. */
export const scriptFromClip = (c: { text?: { content?: string } } | null | undefined) => (c?.text?.content ?? "").replace(/\s+/g, " ").trim();
