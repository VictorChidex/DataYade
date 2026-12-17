"""Thumbnails: one still frame of the composed timeline (all tracks, effects and titles), optionally with a big title on top.

Method: shift the timeline so the chosen moment becomes time 0, keep only what is on screen right then, render a fraction of a
second with the normal renderer, and keep its first frame as a JPEG. That is fast even at the end of a long timeline. Clips with
reverse playback or animation keyframes cannot be shifted safely, so for those we render from the start and seek instead."""
import subprocess
from pathlib import Path

from .renderer import AssetRef, build_command
from .timeline import Clip, TextSpec, Timeline, Track

SPAN = 0.4          # seconds of timeline rendered around the chosen moment
EPS = 1e-6
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def window_timeline(tl: Timeline, t: float, span: float = SPAN) -> Timeline | None:
    """The part of `tl` between t and t+span, moved to start at 0. None if a visible clip can't be shifted exactly."""
    tracks = []
    for tr in tl.tracks:
        keep = []
        for c in tr.clips:
            end = c.start + c.duration
            if end <= t + EPS or c.start >= t + span:
                continue
            if c.reverse or c.keys:
                return None
            d = max(0.0, t - c.start)                      # how much of the clip lies before t
            new_dur = min(end, t + span) - max(c.start, t)
            keep.append(c.model_copy(update={
                "start": max(0.0, c.start - t), "duration": new_dur, "in_point": c.in_point + d * c.speed,
                "fade_in": max(0.0, c.fade_in - d), "fade_out": 0.0 if end > t + span else min(c.fade_out, new_dur)}))
        tracks.append(tr.model_copy(update={"clips": keep}))
    return tl.model_copy(update={"tracks": tracks})


def with_title(tl: Timeline, title: str, dur: float) -> Timeline:
    """Add a bold title across the lower third, on its own text track on top of everything."""
    spec = TextSpec(content=title, size=120, color="#ffffff", position="bottom", box=True)
    track = Track(id="thumb-title", kind="text", clips=[Clip(id="thumb-title-1", start=0, duration=max(dur, 0.1), text=spec)])
    return tl.model_copy(update={"tracks": [*tl.tracks, track]})


def make_still(tl: Timeline, refs: dict[str, AssetRef], at: float, out_jpg: Path, workdir: Path, ffmpeg: str, font: str | None,
               encoder: str, enc_args: list[str], title: str = "", quality: int = 3) -> None:
    """Write the frame at `at` seconds to out_jpg. Raises RuntimeError with FFmpeg's message on failure."""
    work = window_timeline(tl, at)
    seek = 0.0
    if work is None:                                # fallback: render from the start up to the moment and seek
        work, seek = tl, at
    if title.strip():
        work = with_title(work, title.strip(), max(work.total_duration(), SPAN))
    if work.total_duration() <= 0:
        # nothing on screen at that moment and no title: a plain black frame at the project's size
        r = subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s={tl.width}x{tl.height}", "-frames:v", "1",
                            "-q:v", str(quality), str(out_jpg)], capture_output=True, text=True, timeout=60, creationflags=_NOWIN)
        if r.returncode != 0 or not out_jpg.exists():
            raise RuntimeError("Could not create the frame: " + r.stderr[-400:])
        return
    tmp = workdir / "still.mp4"
    cmd, dur = build_command(work, refs, str(tmp), encoder, enc_args, ffmpeg, font, str(workdir), None)
    if seek > 0:                                    # stop the render shortly after the moment we want
        i = cmd.index("-t")
        cmd[i + 1] = f"{min(dur, seek + 0.5):.3f}"
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, creationflags=_NOWIN)
    if r.returncode != 0 or not tmp.exists():
        raise RuntimeError("FFmpeg failed: " + r.stderr[-600:])
    r = subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", f"{seek:.3f}", "-i", str(tmp), "-frames:v", "1", "-q:v", str(quality), str(out_jpg)],
                       capture_output=True, text=True, timeout=120, creationflags=_NOWIN)
    if r.returncode != 0 or not out_jpg.exists():
        raise RuntimeError("Could not extract the frame: " + r.stderr[-400:])
