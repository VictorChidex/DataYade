"""Hardware compatibility check for the machine DataYade's processing runs on (the PC in local and desktop mode, the
server when hosted): CPU, memory, disk, GPUs, FFmpeg and which hardware encoders really work, local transcription,
and which processing modes exist. facts() looks at the machine; assess() turns facts into pass/warn/fail checks and
is pure, so the rules are unit-tested."""
import ctypes
import importlib.util
import os
import platform
import re
import shutil
import subprocess
import sys
import time

from . import mediatools
from .config import settings

_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ENCODERS = [("h264_nvenc", "NVIDIA", "H.264"), ("hevc_nvenc", "NVIDIA", "H.265"),
            ("h264_qsv", "Intel Quick Sync", "H.264"), ("hevc_qsv", "Intel Quick Sync", "H.265"),
            ("h264_amf", "AMD", "H.264"), ("hevc_amf", "AMD", "H.265"),
            ("h264_videotoolbox", "Apple VideoToolbox", "H.264"), ("hevc_videotoolbox", "Apple VideoToolbox", "H.265")]
GB = 1024 ** 3
_cache: dict = {}
CACHE_SECONDS = 600


def _run(args: list[str], timeout: float = 10) -> str:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=_NOWIN)
        return r.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def cpu_name() -> str:
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    if sys.platform == "darwin":
        name = _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip()
        if name:
            return name
    if os.path.exists("/proc/cpuinfo"):
        with open("/proc/cpuinfo", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def ram_bytes() -> int | None:
    if sys.platform == "win32":
        class MemStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MemStatus()
        m.dwLength = ctypes.sizeof(MemStatus)
        return int(m.ullTotalPhys) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None
    if sys.platform == "darwin":
        out = _run(["sysctl", "-n", "hw.memsize"]).strip()
        return int(out) if out.isdigit() else None
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        return None


def gpu_names() -> list[str]:
    if sys.platform == "win32":
        out = _run(["powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }"], timeout=15)
    elif sys.platform == "darwin":
        out = "\n".join(m.group(1) for m in re.finditer(r"Chipset Model:\s*(.+)", _run(["system_profiler", "SPDisplaysDataType"], 20)))
    else:
        out = "\n".join(l.split(": ", 1)[-1] for l in _run(["lspci"]).splitlines() if "VGA" in l or "3D controller" in l)
    names = [l.strip() for l in out.splitlines() if l.strip()]
    return [n for n in names if "basic display" not in n.lower() and "remote display" not in n.lower()]


def ffmpeg_info() -> dict:
    ff = mediatools.find_bin("ffmpeg")
    if not ff:
        return {"found": False, "version": None, "encoders": []}
    first = _run([ff, "-hide_banner", "-version"]).splitlines()[:1]
    version = first[0].split(" Copyright")[0].removeprefix("ffmpeg version ").strip() if first else None
    listed = _run([ff, "-hide_banner", "-encoders"], 20)
    encs = []
    for name, vendor, codec in ENCODERS:
        present = re.search(rf"\s{name}\s", listed) is not None
        encs.append({"name": name, "vendor": vendor, "codec": codec, "listed": present,
                     "works": present and mediatools.encoder_works(name)})
    return {"found": bool(mediatools.find_bin("ffprobe")), "version": version, "encoders": encs}


def transcription_info() -> dict:
    if settings.transcribe_engine == "off":
        return {"available": False, "reason": "turned off (DY_TRANSCRIBE_ENGINE=off)"}
    if importlib.util.find_spec("faster_whisper") is None or importlib.util.find_spec("ctranslate2") is None:
        return {"available": False, "reason": "speech-to-text packages not installed"}
    if not (settings.transcribe_model_dir / "model.bin").exists():
        return {"available": False, "reason": f"model not found in {settings.transcribe_model_dir.name}"}
    try:
        from .transcribe import pick_device
        device = pick_device()
    except Exception as e:  # noqa: BLE001
        return {"available": False, "reason": str(e)[:200]}
    return {"available": True, "model": settings.transcribe_model_dir.name, "device": device}


def _disk_free(path) -> int | None:
    p = os.path.abspath(path)
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return None


def facts() -> dict:
    ram = ram_bytes()
    free = _disk_free(settings.media_dir)
    return {"os": f"{platform.system()} {platform.release()}", "os_version": platform.version(), "arch": platform.machine(),
            "cpu": cpu_name(), "cores": os.cpu_count() or 0, "ram_gb": round(ram / GB, 1) if ram else None,
            "disk_free_gb": round(free / GB, 1) if free is not None else None, "gpus": gpu_names(),
            "ffmpeg": ffmpeg_info(), "transcription": transcription_info(),
            "live_studio": bool(settings.livekit_key and settings.livekit_secret)}


def assess(f: dict) -> list[dict]:
    """Pass / warn / fail checks with a plain explanation. 'fail' means a core feature can't work."""
    out = []

    def add(key, status, label, detail):
        out.append({"key": key, "status": status, "label": label, "detail": detail})

    ff = f["ffmpeg"]
    if not ff["found"]:
        add("ffmpeg", "fail", "FFmpeg", "FFmpeg and FFprobe are needed for exports, thumbnails and previews. Install FFmpeg or set DY_FFMPEG_DIR.")
    else:
        add("ffmpeg", "pass", "FFmpeg", f"Found ({ff['version'] or 'version unknown'}).")
    working = [e for e in ff["encoders"] if e["works"]]
    if working:
        h264 = [e for e in working if e["codec"] == "H.264"]
        add("gpu_encode", "pass", "Hardware video encoding",
            f"Exports use {h264[0]['vendor'] if h264 else working[0]['vendor']} ({', '.join(e['name'] for e in working)}).")
    elif ff["found"]:
        add("gpu_encode", "warn", "Hardware video encoding",
            "No working hardware encoder: exports use the CPU (libx264). Everything works, exports are slower.")
    ram = f["ram_gb"]
    if ram is None:
        add("ram", "warn", "Memory", "Could not read the amount of memory.")
    elif ram < 4:
        add("ram", "fail", "Memory", f"{ram} GB. At least 4 GB is needed; 8 GB or more is recommended.")
    elif ram < 8:
        add("ram", "warn", "Memory", f"{ram} GB. Editing works; long or 4K projects and the live studio will be slow. 8 GB or more is recommended.")
    else:
        add("ram", "pass", "Memory", f"{ram} GB.")
    cores = f["cores"]
    add("cpu", "pass" if cores >= 4 else "warn", "Processor",
        f"{f['cpu']}, {cores} threads." + ("" if cores >= 4 else " Exports and transcription will be slow; 4 or more threads recommended."))
    disk = f["disk_free_gb"]
    if disk is None:
        add("disk", "warn", "Free disk space", "Could not read free space.")
    else:
        status = "fail" if disk < 5 else "warn" if disk < 20 else "pass"
        add("disk", status, "Free disk space", f"{disk} GB free where media is stored."
            + {"fail": " Under 5 GB: uploads and exports may fail.", "warn": " Under 20 GB: recordings and exports fill disks fast.", "pass": ""}[status])
    t = f["transcription"]
    add("transcription", "pass" if t["available"] else "warn", "Captions (local speech-to-text)",
        f"Ready ({t['model']}, on the {'NVIDIA GPU' if t.get('device') == 'cuda' else 'CPU'})." if t["available"] else f"Not available: {t['reason']}. Everything else works.")
    add("live", "pass" if f["live_studio"] else "warn", "Live studio",
        "LiveKit keys are set." if f["live_studio"] else "LiveKit keys are not set: the live studio is off. See LOCAL_DEVELOPMENT.md.")
    return out


def ai_gpu() -> dict:
    """The NVIDIA GPU as PyTorch sees it (what AI pictures and GPU speech to text use)."""
    if importlib.util.find_spec("torch") is None:
        return {"available": False, "reason": "PyTorch isn't installed (scripts/setup-gpu.ps1 installs it on a PC with an NVIDIA GPU)"}
    try:
        import torch
        if not torch.cuda.is_available():
            return {"available": False, "reason": "PyTorch is installed but can't use an NVIDIA GPU (update the driver)"}
        p = torch.cuda.get_device_properties(0)
        return {"available": True, "name": p.name, "memory_gb": round(p.total_memory / GB, 1), "cuda": torch.version.cuda or ""}
    except Exception as e:  # noqa: BLE001
        return {"available": False, "reason": f"PyTorch failed to start ({type(e).__name__})"}


def ai_parts(transcription: dict | None = None) -> list[dict]:
    """Which AI features this machine can run right now, and why not. Not part of the pass/warn checks: most machines
    run DataYade without them."""
    from . import aiaudio, imagegen
    out = []

    def add(key, label, ready, detail):
        out.append({"key": key, "label": label, "ready": bool(ready), "detail": detail})

    gpu = ai_gpu()
    add("gpu", "Graphics card for AI", gpu["available"],
        f"{gpu['name']}, {gpu['memory_gb']} GB (CUDA {gpu['cuda']})." if gpu["available"] else gpu["reason"] + ".")
    for key, label, eng, what in (("pictures", "AI pictures", imagegen.get_engine(), "Stable Diffusion 1.5"),
                                  ("voice", "AI voice", aiaudio.get_voice(), "Kokoro-82M and Piper"),
                                  ("clean", "Voice clean-up", aiaudio.get_clean(), "DeepFilterNet 3")):
        try:
            ok, why = eng.status()
        except Exception as e:  # noqa: BLE001
            ok, why = False, f"could not check ({type(e).__name__})"
        add(key, label, ok, f"Ready ({what})." if ok else why.rstrip(".") + ".")
    t = transcription if transcription is not None else transcription_info()
    on_gpu = t.get("available") and t.get("device") == "cuda"
    add("speech_gpu", "Speech to text on the GPU", on_gpu,
        f"Ready ({t['model']} on the NVIDIA GPU)." if on_gpu else
        f"Runs on the CPU ({t['model']})." if t.get("available") else f"Speech to text isn't available: {t.get('reason', 'unknown')}.")
    return out


def processing_modes() -> list[dict]:
    """Where heavy work can run. Cloud processing doesn't exist yet: it is reported, never pretended."""
    return [{"key": "local", "label": "This computer", "available": mediatools.available(),
             "detail": "FFmpeg on this machine renders exports, previews and thumbnails."},
            {"key": "cloud", "label": "Cloud processing", "available": False,
             "detail": "Not configured. Cloud render and GPU workers are planned (CLOUD_ARCHITECTURE.md)."}]


def report(refresh: bool = False) -> dict:
    now = time.time()
    if refresh or not _cache or now - _cache["at"] > CACHE_SECONDS:
        if refresh:  # a new driver or a freshly installed FFmpeg should show up, and exports should use it
            for fn in (mediatools.find_bin, mediatools.encoder_works, mediatools.pick_encoder):
                fn.cache_clear()
        f = facts()
        _cache.update(at=now, data={"facts": f, "checks": assess(f), "modes": processing_modes(), "ai": ai_parts(f["transcription"])})
    d = _cache["data"]
    worst = "fail" if any(c["status"] == "fail" for c in d["checks"]) else "warn" if any(c["status"] == "warn" for c in d["checks"]) else "pass"
    return {**d, "overall": worst, "checked_at": int(_cache["at"])}
