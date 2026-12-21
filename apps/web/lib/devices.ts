/** Studio device settings: remembered on this browser, applied when joining. Browser APIs only. */

export type DevicePrefs = {
  camId: string;          // "" = default
  micId: string;          // "" = default, "off" = listen only
  speakerId: string;      // "" = default output
  noiseSuppression: boolean;
  echoCancellation: boolean;
  autoGainControl: boolean;
  mirror: boolean;        // flips only your own preview; others always see you unflipped
};

export const DEFAULT_PREFS: DevicePrefs = {
  camId: "", micId: "", speakerId: "", noiseSuppression: true, echoCancellation: true, autoGainControl: true, mirror: true,
};

const KEY = "dy.studio.devices";

type Store = Pick<Storage, "getItem" | "setItem">;

/** Saved settings merged over the defaults; anything malformed falls back to the default. */
export function loadPrefs(store?: Store | null): DevicePrefs {
  try {
    const raw = JSON.parse(store?.getItem(KEY) ?? "null");
    if (!raw || typeof raw !== "object") return { ...DEFAULT_PREFS };
    const out = { ...DEFAULT_PREFS };
    for (const k of Object.keys(DEFAULT_PREFS) as (keyof DevicePrefs)[]) {
      if (typeof raw[k] === typeof DEFAULT_PREFS[k]) (out as Record<string, unknown>)[k] = raw[k];
    }
    return out;
  } catch { return { ...DEFAULT_PREFS }; }
}

export function savePrefs(p: DevicePrefs, store?: Store | null): void {
  try { store?.setItem(KEY, JSON.stringify(p)); } catch { /* private mode or full: settings just aren't remembered */ }
}

/** Capture options for the microphone: the chosen device plus the three processing switches. */
export function micOptions(p: DevicePrefs): { deviceId?: string; noiseSuppression: boolean; echoCancellation: boolean; autoGainControl: boolean } {
  return { ...(p.micId && p.micId !== "off" ? { deviceId: p.micId } : {}),
    noiseSuppression: p.noiseSuppression, echoCancellation: p.echoCancellation, autoGainControl: p.autoGainControl };
}

/** A saved device that is no longer plugged in falls back to the default instead of failing to join. */
export function present(id: string, devices: { deviceId: string }[], keep: string[] = []): string {
  return !id || keep.includes(id) || devices.some(d => d.deviceId === id) ? id : "";
}

/** Loudness 0..1 from an analyser's time-domain bytes (128 = silence). RMS, scaled so normal speech fills most of the bar. */
export function level(samples: ArrayLike<number>): number {
  if (!samples.length) return 0;
  let sum = 0;
  for (let i = 0; i < samples.length; i++) { const v = (samples[i] - 128) / 128; sum += v * v; }
  return Math.min(1, Math.sqrt(sum / samples.length) * 4);
}

/** Choosing where sound plays needs HTMLMediaElement.setSinkId (Chrome, Edge; not every browser). */
export function canPickSpeaker(proto: object | undefined = typeof HTMLMediaElement !== "undefined" ? HTMLMediaElement.prototype : undefined): boolean {
  return !!proto && "setSinkId" in proto;
}
