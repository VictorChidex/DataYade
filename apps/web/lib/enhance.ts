/** "Enhance audio" in the editor preview. The export runs highpass 80 Hz → noise reduction (afftdn) → loudnorm to
 * -16 LUFS. The browser approximates the first and last: the same 80 Hz highpass, a gentle compressor, and a slow
 * automatic gain that steers the short-term level towards the target. Noise reduction is export-only. */
export const ENHANCE_HIGHPASS_HZ = 80;
export const ENHANCE_TARGET_DB = -16;   // RMS stand-in for the export's -16 LUFS
export const ENHANCE_MIN_GAIN = 0.25;   // -12 dB
export const ENHANCE_MAX_GAIN = 4;      // +12 dB
export const ENHANCE_SILENCE_DB = -50;  // quieter than this is a pause: hold the gain (don't pump up the noise)

/** Level of a block of samples in dBFS (RMS); -Infinity for silence. */
export function rmsDb(samples: ArrayLike<number>): number {
  let s = 0;
  for (let i = 0; i < samples.length; i++) s += samples[i] * samples[i];
  return samples.length && s > 0 ? 10 * Math.log10(s / samples.length) : -Infinity;
}

/** Next gain of the levelling stage after one measurement: moves part of the way (`rate`, 0–1) towards the gain that
 * would bring `levelDb` (measured before this gain) to the target, within ±12 dB. Pauses keep the current gain. */
export function levelStep(current: number, levelDb: number, rate = 0.15): number {
  if (!(levelDb > ENHANCE_SILENCE_DB)) return current;
  const want = Math.min(ENHANCE_MAX_GAIN, Math.max(ENHANCE_MIN_GAIN, 10 ** ((ENHANCE_TARGET_DB - levelDb) / 20)));
  // move in dB, so raising and lowering feel the same
  const cur = 20 * Math.log10(current), tgt = 20 * Math.log10(want);
  return 10 ** ((cur + (tgt - cur) * rate) / 20);
}
