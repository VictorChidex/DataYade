"""FFmpeg/ffprobe discovery, probing, and hardware-encoder detection."""
import glob
import json
import os
import shutil
import subprocess
from functools import lru_cache

from .config import settings

_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@lru_cache
def find_bin(name: str) -> str | None:
    if settings.ffmpeg_dir:
        p = shutil.which(name, path=settings.ffmpeg_dir)
        if p:
            return p
    p = shutil.which(name)
    if p:
        return p
    pattern = os.path.expandvars(rf"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\*\bin\{name}.exe")
    hits = glob.glob(pattern)
    return hits[0] if hits else None


def available() -> bool:
    return bool(find_bin("ffmpeg") and find_bin("ffprobe"))


def probe(path) -> dict:
    """Return {duration,width,height,fps,has_audio,vcodec,acodec}; {} if unavailable/unreadable."""
    exe = find_bin("ffprobe")
    if not exe:
        return {}
    try:
        r = subprocess.run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                           capture_output=True, text=True, timeout=60, creationflags=_NOWIN)
        data = json.loads(r.stdout or "{}")
    except (subprocess.SubprocessError, ValueError):
        return {}
    out: dict = {"has_audio": False}
    try:
        out["duration"] = float(data.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        pass
    for s in data.get("streams", []):
        if s.get("codec_type") == "video" and "width" not in out:
            out.update(width=s.get("width"), height=s.get("height"), vcodec=s.get("codec_name"))
            n, _, d = (s.get("avg_frame_rate") or "0/1").partition("/")
            try:
                out["fps"] = round(int(n) / int(d or 1), 3) if int(d or 1) else None
            except ValueError:
                pass
        elif s.get("codec_type") == "audio":
            out.update(has_audio=True, acodec=s.get("codec_name"))
    return out


HW_H264 = ("h264_nvenc", "h264_qsv", "h264_amf", "h264_videotoolbox")  # NVIDIA, Intel, AMD, Apple


@lru_cache
def encoder_works(enc: str) -> bool:
    """A listed encoder is not necessarily usable (no GPU or driver), so try a real one-frame encode."""
    ff = find_bin("ffmpeg")
    if not ff:
        return False
    try:
        r = subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.1",
                            "-frames:v", "1", "-c:v", enc, "-f", "null", "-"],
                           capture_output=True, timeout=20, creationflags=_NOWIN)
        return r.returncode == 0
    except subprocess.SubprocessError:
        return False


@lru_cache
def pick_encoder(prefer_hw: bool = True) -> tuple[str, list[str]]:
    """Choose an H.264 encoder: the first hardware one that really works, else the CPU (libx264)."""
    if prefer_hw:
        for enc in HW_H264:
            if encoder_works(enc):
                return enc, ["-b:v", "8M"] if enc != "h264_qsv" else ["-global_quality", "23"]
    return "libx264", ["-preset", "veryfast", "-crf", "20"]


_FONTS = [r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\segoeui.ttf",
          "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
          "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf"]


@lru_cache
def find_font() -> str | None:
    """Font used for burned-in text. DY_FONT_FILE overrides; otherwise a common system font."""
    for p in ([settings.font_file] if settings.font_file else []) + _FONTS:
        if p and os.path.isfile(p):
            return p
    return None


def thumbnail(src, dst, media_type: str, duration: float | None) -> bool:
    ff = find_bin("ffmpeg")
    if not ff:
        return False
    seek = [] if media_type == "image" else ["-ss", f"{min(1.0, (duration or 2) / 2):.2f}"]
    r = subprocess.run([ff, "-v", "error", "-y", *seek, "-i", str(src), "-frames:v", "1",
                        "-vf", "scale=240:-2", "-q:v", "5", str(dst)],
                       capture_output=True, timeout=60, creationflags=_NOWIN)
    return r.returncode == 0 and os.path.exists(dst)


PEAKS_PER_SEC = 50


def waveform(src) -> list[int] | None:
    """Peak amplitude (0-255) per 1/50 s, decoded via FFmpeg to 4 kHz mono PCM."""
    ff = find_bin("ffmpeg")
    if not ff:
        return None
    r = subprocess.run([ff, "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "4000",
                        "-f", "s16le", "-"], capture_output=True, timeout=600, creationflags=_NOWIN)
    if r.returncode != 0:
        return None
    import numpy as np  # vectorised: a 30-minute file takes milliseconds and does not starve request threads of the GIL
    a = np.abs(np.frombuffer(r.stdout[: len(r.stdout) // 2 * 2], dtype="<i2").astype(np.int32))
    if not len(a):
        return []
    step = 4000 // PEAKS_PER_SEC
    return np.minimum(255, np.maximum.reduceat(a, np.arange(0, len(a), step)) * 255 // 32768).tolist()


def find_silences(peaks: list[int], pps: int, db: float = -35.0, min_len: float = 0.6, pad: float = 0.12) -> list[list[float]]:
    """Quiet stretches (seconds in the source) from waveform peaks: runs below `db` that last at least `min_len`.
    `pad` seconds of each silence are kept next to speech so words aren't clipped (not at the file's very start/end)."""
    if not peaks:
        return []
    limit = 255 * 10 ** (min(0.0, max(-80.0, db)) / 20)
    total = len(peaks) / pps
    out: list[list[float]] = []
    i = 0
    while i < len(peaks):
        if peaks[i] >= limit:
            i += 1
            continue
        j = i
        while j < len(peaks) and peaks[j] < limit:
            j += 1
        a, b = i / pps, j / pps
        if b - a >= min_len:
            a2 = a if i == 0 else a + pad
            b2 = b if j >= len(peaks) else b - pad
            if b2 - a2 > 0.05:
                out.append([round(a2, 3), round(min(b2, total), 3)])
        i = j
    return out


PROXY_MIN_HEIGHT = 720  # only heavier sources get a proxy


def make_proxy(src, dst) -> bool:
    """Small, seek-friendly H.264 copy (540p, short GOP) used only for editor preview."""
    ff = find_bin("ffmpeg")
    if not ff:
        return False
    tmp = str(dst) + ".part.mp4"
    r = subprocess.run([ff, "-v", "error", "-y", "-i", str(src), "-vf", "scale=-2:540", "-c:v", "libx264",
                        "-preset", "veryfast", "-crf", "30", "-g", "25", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", tmp],
                       capture_output=True, timeout=3600, creationflags=_NOWIN)
    if r.returncode != 0:
        if os.path.exists(tmp):
            os.unlink(tmp)
        return False
    os.replace(tmp, dst)
    return True


@lru_cache
def graph_file_flag() -> str:
    """How to give FFmpeg a filtergraph from a file (Windows caps command lines at ~32k chars, and
    effect-heavy timelines exceed that). FFmpeg >=7 uses `-/filter_complex`; older builds use `-filter_complex_script`."""
    ff = find_bin("ffmpeg")
    if ff:
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
            fh.write("color=c=black:s=16x16:d=0.1[v]")
        try:
            r = subprocess.run([ff, "-v", "error", "-/filter_complex", fh.name, "-map", "[v]", "-f", "null", "-"],
                               capture_output=True, timeout=20, creationflags=_NOWIN)
            if r.returncode == 0:
                return "-/filter_complex"
        except subprocess.SubprocessError:
            pass
        finally:
            os.unlink(fh.name)
    return "-filter_complex_script"
