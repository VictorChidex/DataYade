"""Timeline -> FFmpeg command. Pure function (testable without running FFmpeg)."""
import os
import re
from dataclasses import dataclass

from .timeline import Timeline

PRESETS = {
    "1080p":  {"width": 1920, "height": 1080, "fps": 30},
    "720p":   {"width": 1280, "height": 720,  "fps": 30},
    "vertical-1080": {"width": 1080, "height": 1920, "fps": 30},  # 9:16
    "square-1080":   {"width": 1080, "height": 1080, "fps": 30},  # 1:1
    "portrait-4x5":  {"width": 1080, "height": 1350, "fps": 30},  # 4:5
}


@dataclass
class AssetRef:
    path: str
    media_type: str  # video|audio|image
    has_audio: bool


def _interp(points: list[tuple[float, float]], var: str, eases: list[bool] | None = None) -> str:
    """FFmpeg expression of `var` through (time, value) points; holds the ends. Each segment is linear, or eased (smoothstep:
    slow start and stop) when `eases[i]` is set for the point it starts from. Same maths as the editor preview."""
    if len(points) == 1:
        return f"{points[0][1]:.5f}"
    expr = f"{points[-1][1]:.5f}"
    for i, ((t0, v0), (t1, v1)) in reversed(list(enumerate(zip(points, points[1:])))):
        u = f"({var}-{t0:.4f})/{t1 - t0:.4f}"
        if eases and eases[i]:
            u = f"({u})*({u})*(3-2*({u}))"
        expr = f"if(lt({var},{t1:.4f}),{v0:.5f}+({v1 - v0:.5f})*{u},{expr})"
    return f"if(lte({var},{points[0][0]:.4f}),{points[0][1]:.5f},{expr})"


def _envelope(c) -> str:
    """Per-frame volume following the clip's gain points (clip-local seconds). Empty when the clip has none."""
    pts: dict[float, float] = {}
    for k in sorted(c.vol_keys, key=lambda k: k.t):
        pts[round(k.t, 3)] = k.gain  # two points at the same instant: the later one wins (avoids a divide by zero)
    if not pts:
        return ""
    return f",volume='{_interp(sorted(pts.items()), 't')}':eval=frame"


# Speech clean-up for the "Enhance audio" clip option: remove rumble below the voice, reduce steady background noise,
# then even out loudness to a streaming-friendly level (about -16 LUFS) without clipping.
ENHANCE_CHAIN = "highpass=f=80,afftdn=nr=14:nf=-45:tn=1,loudnorm=I=-16:TP=-1.5:LRA=11"


# "Duck": dip a clip (music) by roughly 12-14 dB while the voice is above about -34 dB; quick attack, 0.3 s release so it is back up within a short pause.
DUCK_FILTER = "sidechaincompress=threshold=0.02:ratio=6:attack=20:release=300:makeup=1"


def _atempo(speed: float) -> str:
    parts = []
    while speed > 2.0:
        parts.append("atempo=2.0"); speed /= 2.0
    while speed < 0.5:
        parts.append("atempo=0.5"); speed /= 0.5
    if abs(speed - 1.0) > 1e-6 or parts:
        parts.append(f"atempo={speed:.5f}")
    return ",".join(parts)  # empty at normal speed: atempo=1 is a no-op that also cut delayed audio short on FFmpeg 9


def _fpath(p: str) -> str:
    """Escape a filesystem path for use inside a single-quoted filtergraph option value."""
    return p.replace("\\", "/").replace(":", "\\:").replace("'", "")


JOIN_FADE = 0.012  # seconds: tiny fade either side of a cut so the waveform jump does not click


def _join_edges(t, c) -> tuple[bool, bool]:
    """(start_is_cut, end_is_cut): another clip on this track touches this one's start/end and the sound does not simply
    continue across (different file, speed, or a jump in the source). Continuous joins are left untouched."""
    sp = c.speed or 1
    def touches(o, before: bool) -> bool:
        if o is c or o.text or o.muted or o.freeze or c.freeze:
            return False
        gap = (c.start - (o.start + o.duration)) if before else (o.start - (c.start + c.duration))
        if abs(gap) > 0.002:
            return False
        if o.asset_id == c.asset_id and not o.reverse and not c.reverse:
            first, second = (o, c) if before else (c, o)
            if abs(first.in_point + first.duration * (first.speed or 1) - second.in_point) < 0.005:
                return False  # same source carrying straight on (even if the speed changes here, as in a speed ramp)
        return True
    return any(touches(o, True) for o in t.clips), any(touches(o, False) for o in t.clips)


def _meta_escape(s: str) -> str:
    """ffmetadata values: '=', ';', '#', '\\' and newlines must be escaped."""
    return "".join("\\" + ch if ch in "=;#\\\n" else ch for ch in s.replace("\r", " "))


def chapters_ffmetadata(markers, start: float, end: float) -> str | None:
    """Chapter list (ffmetadata text) for the part of the timeline from `start` to `end` seconds, or None if there are no markers in it.

    Each marker starts a chapter that runs to the next marker (the last one to `end`). Times are relative to the exported part. If the first
    marker is not at the very start, a chapter named "Start" covers the opening so the list begins at 0:00 (players and YouTube expect that).
    """
    pts: list[tuple[float, str]] = []
    for m in sorted(markers, key=lambda m: m.t):
        if start - 1e-6 <= m.t < end - 0.05:
            rel = round(max(0.0, m.t - start), 3)
            if not pts or rel - pts[-1][0] >= 0.05:
                pts.append((rel, m.label.strip()))
    if not pts:
        return None
    if pts[0][0] > 0.05:
        pts.insert(0, (0.0, "Start"))
    length = end - start
    lines = [";FFMETADATA1"]
    for i, (t, label) in enumerate(pts):
        nxt = pts[i + 1][0] if i + 1 < len(pts) else length
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(round(t * 1000))}", f"END={int(round(nxt * 1000))}",
                  f"title={_meta_escape(label or f'Chapter {i + 1}')}"]
    return "\n".join(lines) + "\n"


_UNSAFE_NAME = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')


def export_title(name: str) -> str:
    """The project name as an export's title tag: one line, no control characters, at most 160 characters."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", name or "").split())[:160]


def export_filename(name: str, fmt: str, window: tuple[float, float] | None = None, fallback: str = "render") -> str:
    """A download name made from the project name ("Summer vlog.mp4", "Summer vlog 0m10s-0m12s.mp3"): characters Windows
    and macOS refuse are dropped, and an empty or dot-only name falls back to `fallback`."""
    base = " ".join(_UNSAFE_NAME.sub(" ", name or "").split()).strip(" .")[:120].rstrip(" .") or fallback
    if window:
        f = lambda s: f"{int(s // 60)}m{round(s % 60, 1):g}s"
        base += f" {f(window[0])}-{f(window[1])}"
    return f"{base}.{fmt}"


# A clip that ends this long before a range starts can still be heard in it: the ducking compressor lets go over 300 ms.
WINDOW_TAIL = 1.0


def _touches_window(c, start: float, end: float) -> bool:
    """Whether a clip can affect the output of a range export of [start, end): everything a clip draws or plays stays
    inside its own span on the timeline, except the ducking release just after it ends."""
    return c.start < end and c.start + c.duration > start - WINDOW_TAIL


def build_command(tl: Timeline, assets: dict[str, AssetRef], out_path: str, encoder: str,
                  enc_args: list[str], ffmpeg: str = "ffmpeg", font: str | None = None,
                  workdir: str | None = None, graph_flag: str | None = None, audio_only: str = "",
                  window: tuple[float, float] | None = None, chapters: bool = True, title: str = "",
                  year: int | None = None) -> tuple[list[str], float]:
    """audio_only: \"\" for a video file, or \"mp3\" / \"wav\" for a sound-only file (no picture is built at all).
    window: (start, end) seconds of the timeline to keep. Clips that cannot reach the window are left out; the rest is composed on the
    timeline's own clock and the output is cut to the window, so reverse, animation and ducking inside the range are exactly as in a full export. Returns the length of what is written."""
    W, H, FPS = tl.width, tl.height, tl.fps
    dur = tl.total_duration()
    if dur <= 0:
        raise ValueError("Timeline is empty")
    full = out_dur = dur
    seek = ""
    if window:
        a0, b0 = max(0.0, window[0]), min(window[1], full)
        if b0 - a0 < 0.05:
            raise ValueError("The chosen range is empty or outside the timeline")
        seek, out_dur = f"{a0:.3f}", b0 - a0
    cmd = [ffmpeg, "-y", "-hide_banner", "-nostdin", "-progress", "pipe:1", "-nostats"]
    inputs: list[tuple] = []  # (clip, asset)
    for t in tl.tracks:
        if t.kind == "text" or t.hidden:
            continue
        for c in sorted(t.clips, key=lambda c: c.start):  # later start = drawn on top
            if window and not _touches_window(c, float(seek), float(seek) + out_dur):
                continue  # cannot be seen or heard in the range: not opened or decoded at all
            a = assets[c.asset_id]
            if t.kind == "video" and a.media_type == "audio":
                raise ValueError("Audio asset placed on a video track")
            if t.kind == "audio" and a.media_type == "image":
                raise ValueError("Image asset placed on an audio track")
            idx = len(inputs)
            if a.media_type == "image":
                cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{c.duration:.3f}", "-i", a.path]
            else:
                cmd += ["-i", a.path]
            inputs.append((t, c, a, idx))

    chapter_idx = None
    if chapters and audio_only in ("", "mp3") and workdir:  # MP4 and MP3 (ID3 CHAP) carry chapters; WAV has no chapter list
        meta = chapters_ffmetadata(tl.markers, float(seek or 0), float(seek or 0) + out_dur)
        if meta:
            mp = os.path.join(workdir, "chapters.txt")
            with open(mp, "w", encoding="utf-8") as fh:
                fh.write(meta)
            chapter_idx = len(inputs)
            cmd += ["-f", "ffmetadata", "-i", mp]

    f = [] if audio_only else [f"color=c=black:s={W}x{H}:r={FPS}:d={dur:.3f},format=yuv420p[v0]"]
    last, n = "v0", 0
    audio_labels = []
    duck_labels = []  # music-like clips that dip under the rest of the audio
    for t, c, a, i in inputs:
        if t.kind == "video" and a.media_type in ("video", "image") and not audio_only:
            n += 1
            fx = c.fx
            if a.media_type == "video" and c.freeze:
                trim = (f"trim=start={c.in_point:.3f}:duration=0.2,setpts=PTS-STARTPTS,"
                        f"tpad=stop_mode=clone:stop_duration={c.duration:.3f},trim=duration={c.duration:.3f},setpts=PTS-STARTPTS")
            elif a.media_type == "video":
                src = c.duration * c.speed
                trim = f"trim=start={c.in_point:.3f}:duration={src:.3f},setpts=PTS-STARTPTS"
                if c.reverse:
                    trim += ",reverse,setpts=PTS-STARTPTS"
                trim += f",setpts=PTS/{c.speed}"
            else:
                trim = f"trim=duration={c.duration:.3f},setpts=PTS-STARTPTS"
            pre = []  # geometry + colour, applied at source resolution before fitting to the canvas
            if fx:
                if (fx.crop_x, fx.crop_y, fx.crop_w, fx.crop_h) != (0, 0, 1, 1):
                    pre.append(f"crop=trunc(iw*{fx.crop_w:.4f}/2)*2:trunc(ih*{fx.crop_h:.4f}/2)*2:"
                               f"trunc(iw*{fx.crop_x:.4f}/2)*2:trunc(ih*{fx.crop_y:.4f}/2)*2")
                pre += {0: [], 90: ["transpose=1"], 180: ["hflip", "vflip"], 270: ["transpose=2"]}[fx.rotate]
                if fx.flip_h:
                    pre.append("hflip")
                if fx.flip_v:
                    pre.append("vflip")
                if (fx.brightness, fx.contrast, fx.saturation) != (0, 1, 1):
                    pre.append(f"eq=brightness={fx.brightness:.3f}:contrast={fx.contrast:.3f}:saturation={fx.saturation:.3f}")
                if fx.blur > 0:
                    pre.append(f"gblur=sigma={fx.blur:.2f}")
                if fx.key_color:  # green screen: the key colour becomes transparent, so what is on the tracks below shows through
                    pre.append(f"chromakey=color=0x{fx.key_color[1:]}:similarity={fx.key_similarity:.3f}:blend={fx.key_blend:.3f}")
                    if fx.key_despill > 0:  # pull the screen's colour cast off the subject: green (or blue) is lowered towards the other two channels
                        kg, kb = int(fx.key_color[3:5], 16), int(fx.key_color[5:7], 16)
                        ch = "green" if kg >= kb else "blue"
                        pre.append(f"despill=type={ch}:mix=0.5:expand=0:{ch}={-fx.key_despill:.3f}")
            fade = ""
            if c.fade_in > 0:
                fade += f",fade=t=in:st=0:d={c.fade_in:.3f}:alpha=1"
            if c.fade_out > 0:
                fade += f",fade=t=out:st={max(0.0, c.duration - c.fade_out):.3f}:d={c.fade_out:.3f}:alpha=1"
            ks = sorted(c.keys, key=lambda k: k.t)
            animated = len(ks) > 0
            anim_opacity = animated and any(k.opacity != 1 for k in ks)
            keyed = bool(fx and fx.key_color)
            pix = "yuva420p" if (fade or anim_opacity or keyed) else "yuv420p"  # alpha lets a clip blend with what is beneath
            chain = trim + "".join("," + p for p in pre)
            inlabel = f"[{i}:v]"
            if fx and fx.fit == "blur":  # whole picture centred over a blurred copy that fills the canvas (the usual look for landscape clips on a vertical canvas)
                sw, sh = max(2, W // 8 // 2 * 2), max(2, H // 8 // 2 * 2)  # blur a small copy (fast), then enlarge it smoothly
                f.append(f"{inlabel}{chain},split=2[bgs{n}][fgs{n}]")
                f.append(f"[bgs{n}]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},gblur=sigma=5,scale={W}:{H}:flags=bilinear[bgb{n}]")
                f.append(f"[fgs{n}]scale={W}:{H}:force_original_aspect_ratio=decrease[fgb{n}]")
                f.append(f"[bgb{n}][fgb{n}]overlay=(W-w)/2:(H-h)/2[bl{n}]")
                inlabel, chain = f"[bl{n}]", f"null,setsar=1,fps={FPS},format={pix}{fade}"
            elif fx and fx.fit == "cover":  # fill the canvas: scale up until both sides are covered, then keep the chosen part
                chain += (f",scale={W}:{H}:force_original_aspect_ratio=increase,"
                          f"crop={W}:{H}:(in_w-out_w)*{fx.focus_x:.4f}:(in_h-out_h)*{fx.focus_y:.4f},setsar=1,fps={FPS},format={pix}{fade}")
            else:
                chain += (f",scale={W}:{H}:force_original_aspect_ratio=decrease,"
                          f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:{'black@0' if keyed else 'black'},setsar=1,fps={FPS},format={pix}{fade}")
            ox, oy = "(main_w-overlay_w)/2", "(main_h-overlay_h)/2"
            if animated:
                ez = [k.ease for k in ks]
                sc = _interp([(k.t, k.scale) for k in ks], "t", ez)
                chain += f",scale=w='trunc({W}*max(0.05,{sc})/2)*2':h='trunc({H}*max(0.05,{sc})/2)*2':eval=frame"
                if anim_opacity:
                    op = _interp([(k.t, k.opacity) for k in ks], "T", ez)
                    chain += f",geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='alpha(X,Y)*({op})'"
                lt = f"(t-{c.start:.3f})"
                ox += f"+({_interp([(k.t, k.x) for k in ks], lt, ez)})*main_w"
                oy += f"+({_interp([(k.t, k.y) for k in ks], lt, ez)})*main_h"
            chain += f",setpts=PTS+{c.start:.3f}/TB"
            f.append(f"{inlabel}{chain}[c{n}]")
            f.append(f"[{last}][c{n}]overlay=x='{ox}':y='{oy}':eof_action=pass:repeatlast=0[v{n}]")
            last = f"v{n}"
        has_audio = a.has_audio if a.media_type == "video" else a.media_type == "audio"
        if has_audio and not c.muted and not c.freeze:
            src = c.duration * c.speed
            cut_in, cut_out = _join_edges(t, c)
            fin = c.fade_in if c.fade_in > 0 else (min(JOIN_FADE, c.duration / 4) if cut_in else 0)
            fout = c.fade_out if c.fade_out > 0 else (min(JOIN_FADE, c.duration / 4) if cut_out else 0)
            afade = (f",afade=t=in:st=0:d={fin:.3f}" if fin > 0 else "") + \
                (f",afade=t=out:st={max(0.0, c.duration - fout):.3f}:d={fout:.3f}" if fout > 0 else "")
            lbl = f"a{len(audio_labels)}"
            delay = int(round(c.start * 1000))
            f.append(f"[{i}:a]atrim=start={c.in_point:.3f}:duration={src:.3f},asetpts=PTS-STARTPTS,{'areverse,asetpts=PTS-STARTPTS,' if c.reverse else ''}"
                     f"{_atempo(c.speed) + "," if _atempo(c.speed) else ""}{ENHANCE_CHAIN + ',' if c.enhance else ''}volume={c.volume}{_envelope(c)}{afade},aresample=48000,"
                     f"aformat=channel_layouts=stereo,adelay={delay}|{delay}[{lbl}]")
            (duck_labels if c.duck and t.kind == "audio" else audio_labels).append(lbl)
    # Burned-in text: content goes through a file (no filtergraph escaping of user text).
    texts = [] if audio_only else [c for t in tl.tracks if t.kind == "text" and not t.hidden for c in t.clips
                                   if not window or _touches_window(c, float(seek), float(seek) + out_dur)]
    if texts:
        if not font or not workdir:
            raise ValueError("Text clips need a font file and a work directory")
        for k, c in enumerate(texts):
            sp = c.text
            tf = os.path.join(workdir, f"text{k}.txt")
            with open(tf, "w", encoding="utf-8", newline="\n") as fh:  # no "\r\n" on Windows: FFmpeg would draw a blank line
                fh.write(sp.content)
            y = {"top": "h*0.12", "center": "h*0.5", "bottom": "h*0.88"}[sp.position]
            if sp.offset_y:
                y = f"({y}+h*{sp.offset_y:.4f})"
            box = f":box=1:boxcolor=black@0.55:boxborderw={max(4, int(sp.size * H / 1080 * 0.25))}" if sp.box else ""
            deco = ""
            if sp.outline:
                deco += f":borderw={max(1.0, sp.outline * H / 1080):.1f}:bordercolor=0x{sp.outline_color[1:]}"
            if sp.shadow:
                off = max(1.0, sp.shadow * H / 1080)
                deco += f":shadowx={off:.1f}:shadowy={off:.1f}:shadowcolor=black@0.75"
            f.append(f"[{last}]drawtext=fontfile='{_fpath(font)}':textfile='{_fpath(tf)}':expansion=none:"
                     f"fontsize={sp.size * H / 1080:.1f}:fontcolor=0x{sp.color[1:]}:x=(w-text_w)/2:y={y}-text_h/2:{'text_align=C:' if chr(10) in sp.content else ''}"
                     f"enable='between(t,{c.start:.3f},{c.start + c.duration:.3f})'{box}{deco}[t{k}]")
            last = f"t{k}"
    # A silent bed guarantees the audio stream spans the full duration.
    f.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={dur:.3f}[bed]")
    mix_labels = list(audio_labels)
    if duck_labels and audio_labels:
        # voice = everything that is not ducked; it both plays and drives the compressors that lower the ducked clips
        n = len(duck_labels)
        outs = "[vm]" + "".join(f"[vs{k}]" for k in range(n))
        f.append("".join(f"[{l}]" for l in audio_labels) + f"amix=inputs={len(audio_labels)}:normalize=0,asplit={n + 1}{outs}")
        for k, l in enumerate(duck_labels):
            f.append(f"[{l}][vs{k}]{DUCK_FILTER}[{l}d]")
        mix_labels = ["vm"] + [f"{l}d" for l in duck_labels]
    else:
        mix_labels += duck_labels  # nothing to duck under: the clip just plays normally
    mix_in = "".join(f"[{l}]" for l in mix_labels) + "[bed]"
    f.append(f"{mix_in}amix=inputs={len(mix_labels) + 1}:normalize=0:duration=longest,"
             f"atrim=duration={full:.3f},alimiter=limit=0.97[aout]")
    amap, vmap = "[aout]", f"[{last}]"
    if seek:  # keep only the window: cut inside the graph so picture and sound stay in step, then restart the clock at 0
        end = float(seek) + out_dur
        f.append(f"[aout]atrim=start={seek}:end={end:.3f},asetpts=PTS-STARTPTS[awin]")
        amap = "[awin]"
        if not audio_only:
            f.append(f"[{last}]trim=start={seek}:end={end:.3f},setpts=PTS-STARTPTS[vwin]")
            vmap = "[vwin]"
    graph = ";".join(f)
    if workdir and graph_flag:  # long graphs go via a file: command lines are length-limited on Windows
        gp = os.path.join(workdir, "graph.txt")
        with open(gp, "w", encoding="utf-8") as fh:
            fh.write(graph)
        cmd += [graph_flag, gp]
    else:
        cmd += ["-filter_complex", graph]
    tags = []  # title (the project's name) and year; given after -map_metadata so the chapter file cannot replace them
    if export_title(title):
        tags += ["-metadata", f"title={export_title(title)}"]
    if year:
        tags += ["-metadata", f"date={int(year)}"]
    if audio_only:
        codec = ["-c:a", "libmp3lame", "-b:a", "192k", "-id3v2_version", "3"] if audio_only == "mp3" else ["-c:a", "pcm_s16le"]
        if chapter_idx is not None:
            cmd += ["-map_metadata", str(chapter_idx), "-map_chapters", str(chapter_idx)]
        cmd += ["-map", amap, "-vn", *codec, *tags, "-t", f"{out_dur:.3f}", out_path]
        return cmd, out_dur
    if chapter_idx is not None:
        cmd += ["-map_metadata", str(chapter_idx), "-map_chapters", str(chapter_idx)]
    cmd += ["-map", vmap, "-map", amap,
            "-c:v", encoder, *enc_args, "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", *tags, "-t", f"{out_dur:.3f}", out_path]
    return cmd, out_dur
