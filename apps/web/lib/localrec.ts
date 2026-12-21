// Local recording: each browser records its own camera + microphone and uploads the file in order, in chunks.
// The uploader never drops a chunk on a network error: it waits and retries, and it resyncs with the offset the
// server reports, so a chunk that arrived but whose answer was lost is not sent twice.

export type SendResult = { ok: true; received: number } | { ok: false; status: number; detail: string };
export type Sender = (offset: number, data: Blob) => Promise<SendResult>;

const TYPES = ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"];
const AUDIO_TYPES = ["audio/webm;codecs=opus", "audio/webm"];

/** The first WebM type this browser can record ("" when none). */
export function pickMime(supported: (t: string) => boolean, video = true): string {
  return (video ? TYPES : AUDIO_TYPES).find(t => supported(t)) ?? "";
}

/** "Expected offset 123" -> 123 */
export function expectedOffset(detail: string): number | null {
  const m = /Expected offset (\d+)/.exec(detail);
  return m ? Number(m[1]) : null;
}

export function backoff(attempt: number): number {
  return Math.min(15000, 1000 * 2 ** Math.min(attempt, 4));
}

export class ChunkUploader {
  sent = 0;          // bytes the server has
  queued = 0;        // bytes waiting to go
  error = "";        // set when it gave up
  private queue: Blob[] = [];
  private running = false;
  private waiters: (() => void)[] = [];

  private send: Sender;
  private sleep: (ms: number) => Promise<void>;
  private maxTries: number;
  private onChange: () => void;

  constructor(send: Sender, sleep: (ms: number) => Promise<void> = ms => new Promise(r => setTimeout(r, ms)),
              maxTries = 40, onChange: () => void = () => {}) {
    this.send = send; this.sleep = sleep; this.maxTries = maxTries; this.onChange = onChange;
  }

  push(b: Blob) {
    if (this.error || b.size === 0) return;
    this.queue.push(b); this.queued += b.size; this.onChange();
    void this.run();
  }

  /** Resolves once everything pushed so far has arrived (or the uploader gave up). */
  idle(): Promise<void> {
    return !this.running && (this.queue.length === 0 || this.error) ? Promise.resolve() : new Promise(r => this.waiters.push(r));
  }

  private async run() {
    if (this.running) return;
    this.running = true;
    while (this.queue.length && !this.error) {
      const b = this.queue[0];
      const rest = await this.sendOne(b);
      if (rest === null) break;
      this.queue.shift(); this.queued -= b.size; this.onChange();
    }
    this.running = false;
    this.waiters.splice(0).forEach(w => w());
  }

  /** Sends one queued blob; returns null if it gave up. */
  private async sendOne(blob: Blob): Promise<true | null> {
    let b = blob, start = this.sent;
    for (let attempt = 0; attempt < this.maxTries; attempt++) {
      let r: SendResult;
      try { r = await this.send(start, b); } catch (e) { r = { ok: false, status: 0, detail: (e as Error).message }; }
      if (r.ok) { this.sent = r.received; return true; }
      if (r.status === 409) {
        const want = expectedOffset(r.detail);
        if (want === null) return this.fail(r.detail);
        const end = start + b.size;
        if (want >= end) { this.sent = want; return true; }        // the server already has all of it
        if (want < start) return this.fail("The server lost part of the recording");
        b = b.slice(want - start); start = want; this.sent = want; // it has the beginning: send the rest
        continue;
      }
      if (r.status >= 400 && r.status < 500 && r.status !== 408 && r.status !== 429) return this.fail(r.detail || `Upload refused (${r.status})`);
      await this.sleep(backoff(attempt));
    }
    return this.fail("The connection kept failing; the rest of the recording could not be sent");
  }

  private fail(msg: string): null {
    this.error = msg; this.onChange();
    return null;
  }
}

export function mb(bytes: number): string {
  return bytes < 1e6 ? `${Math.max(0, Math.round(bytes / 1e3))} KB` : `${(bytes / 1e6).toFixed(1)} MB`;
}
