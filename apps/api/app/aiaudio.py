"""AI audio on this machine: a voice from text (Kokoro and Piper) and voice clean-up (DeepFilterNet). Nothing is sent anywhere.

- Voice: Kokoro-82M (Apache-2.0 model): 27 natural-sounding US and UK voices. It runs through sherpa-onnx's own
  program (Apache-2.0, data/tools/sherpa) with the sherpa-onnx voice pack in data/models/kokoro, both put there by
  scripts/setup-voices.ps1; or through kokoro-onnx on a GPU PC set up with scripts/setup-gpu.ps1. Text is first made
  ready for it by speechtext.py (numbers in words, names given a pronunciation).
- Voice in many English accents: Piper (MIT program, run as data/tools/piper/piper.exe) with voices trained on VCTK
  (CC BY 4.0: American, Canadian, English, Scottish, Welsh, Irish, Northern Irish, Indian, South African, Australian,
  New Zealand speakers), CMU ARCTIC (free, commercial use allowed: Scottish, Canadian, Indian, US) and single-speaker
  voices (CC BY 4.0, CC BY-SA 4.0, public domain). L2-ARCTIC voices (non-native speakers whose first language is Arabic,
  Mandarin, Hindi, Korean, Spanish or Vietnamese) are CC BY-NC 4.0: hidden unless settings.voice_noncommercial.
  Files in data/models/piper; scripts/setup-voices.ps1 puts them there. Runs on the CPU, several times faster than real time.
- Clean-up: the `deep-filter` command-line program from DeepFilterNet (MIT/Apache-2.0), in data/tools. It removes
  background noise and room echo from speech; it runs on the CPU, faster than real time.

Both run as background jobs, one at a time; results go into the media library as new files (the original is kept).
The engines sit behind small interfaces so the tests (and later a cloud service, with approval) can replace them."""
import logging
import queue
import subprocess
import threading
import time
from pathlib import Path
from typing import Protocol

from .config import settings

log = logging.getLogger("dy.aiaudio")
VOICE_LICENCE = "Kokoro-82M (Apache-2.0) and Piper voices (VCTK CC BY 4.0, CMU ARCTIC, others: see each voice)"
MAX_TEXT = 3000          # characters per voiceover
MAX_CLEAN_MINUTES = 120  # length of media that can be cleaned in one go


class EngineUnavailable(RuntimeError):
    pass


# ---------------------------------------------------------------- voice from text
class VoiceEngine(Protocol):
    name: str

    def status(self) -> tuple[bool, str]: ...

    def voices(self) -> list[str]: ...

    def speak(self, text: str, voice: str, speed: float, out_wav: Path) -> float:
        """Write a WAV file; returns its length in seconds."""


# English voices from Kokoro v1.0 (a = American, b = British; f = female, m = male), best-sounding first within each
# accent, as ranked in Kokoro's own voice list. id -> (name, speaker number in the sherpa-onnx voice pack, what it
# sounds like, what it suits). The "good for" tags are suggestions for picking a voice, not measurements.
KOKORO = {
    "af_heart": ("Heart", 3, "warm, clear and natural; the most lifelike voice", ["motivation", "story", "ads", "explainer"]),
    "af_bella": ("Bella", 2, "bright and lively, with energy", ["ads", "motivation", "story"]),
    "af_nicole": ("Nicole", 6, "soft and close, almost whispered; best on headphones", ["calm", "story"]),
    "af_aoede": ("Aoede", 1, "gentle and smooth", ["calm", "story"]),
    "af_kore": ("Kore", 5, "confident and steady", ["motivation", "explainer"]),
    "af_sarah": ("Sarah", 9, "friendly and even, like a presenter", ["explainer", "ads"]),
    "af_nova": ("Nova", 7, "crisp and modern", ["ads", "explainer"]),
    "af_alloy": ("Alloy", 0, "neutral and clear", ["explainer"]),
    "af_sky": ("Sky", 10, "light and young", ["ads"]),
    "af_jessica": ("Jessica", 4, "casual and chatty", ["ads"]),
    "af_river": ("River", 8, "relaxed and low-key", ["calm"]),
    "am_fenrir": ("Fenrir", 14, "strong and deep, with drive", ["motivation", "story", "ads"]),
    "am_michael": ("Michael", 16, "warm, grounded and trustworthy", ["motivation", "story", "explainer"]),
    "am_puck": ("Puck", 18, "upbeat and expressive", ["ads", "motivation"]),
    "am_onyx": ("Onyx", 17, "very deep and slow-burning", ["motivation", "story"]),
    "am_echo": ("Echo", 12, "smooth and resonant", ["story", "calm"]),
    "am_eric": ("Eric", 13, "clear and businesslike", ["explainer", "ads"]),
    "am_liam": ("Liam", 15, "young and easy-going", ["explainer"]),
    "am_adam": ("Adam", 11, "plain and direct", ["explainer"]),
    "bf_emma": ("Emma", 21, "polished British, warm and composed", ["story", "motivation", "calm", "explainer"]),
    "bf_isabella": ("Isabella", 22, "soft-spoken British", ["calm", "story"]),
    "bf_alice": ("Alice", 20, "bright British", ["ads", "explainer"]),
    "bf_lily": ("Lily", 23, "light British", ["calm"]),
    "bm_george": ("George", 26, "rich, older British; a documentary voice", ["story", "motivation"]),
    "bm_fable": ("Fable", 25, "storyteller British, with character", ["story"]),
    "bm_lewis": ("Lewis", 27, "measured British", ["explainer", "story"]),
    "bm_daniel": ("Daniel", 24, "calm, clear British", ["calm", "explainer"]),
}
VOICES = {k: f"{n} ({'US' if k[0] == 'a' else 'UK'}, {'female' if k[1] == 'f' else 'male'})" for k, (n, *_) in KOKORO.items()}


# ---------------------------------------------------------------- accents (Kokoro and Piper voices)
PIPER_MODELS = {   # short key -> (Piper voice file, licence of the recordings it learned from)
    "vctk": ("en_GB-vctk-medium", "VCTK, CC BY 4.0 (University of Edinburgh)"),
    "arctic": ("en_US-arctic-medium", "CMU ARCTIC, free for any use (Carnegie Mellon University)"),
    "l2": ("en_US-l2arctic-medium", "L2-ARCTIC, CC BY-NC 4.0: non-commercial use only"),
    "alba": ("en_GB-alba-medium", "Alba, CC BY 4.0 (University of Edinburgh)"),
    "nem": ("en_GB-northern_english_male-medium", "OpenSLR 83, CC BY-SA 4.0"),
    "sef": ("en_GB-southern_english_female-low", "OpenSLR 83, CC BY-SA 4.0"),
    "cori": ("en_GB-cori-medium", "LibriVox, public domain"),
    "john": ("en_US-john-medium", "LibriVox, public domain"),
    "kristin": ("en_US-kristin-medium", "LibriVox, public domain"),
}
NONCOMMERCIAL = {"l2"}
# id -> (accent, gender, Piper model key, speaker in that model ("" = single voice)). Accents come from each corpus's
# own speaker list (VCTK speaker-info.txt; CMU ARCTIC's documentation; the L2-ARCTIC paper).
_P = {
    # VCTK
    "p:vctk:p294": ("American", "female", "vctk", "p294"), "p:vctk:p311": ("American", "male", "vctk", "p311"),
    "p:vctk:p299": ("American", "female", "vctk", "p299"), "p:vctk:p345": ("American", "male", "vctk", "p345"),
    "p:vctk:p303": ("Canadian", "female", "vctk", "p303"), "p:vctk:p302": ("Canadian", "male", "vctk", "p302"),
    "p:vctk:p307": ("Canadian", "female", "vctk", "p307"), "p:vctk:p316": ("Canadian", "male", "vctk", "p316"),
    "p:vctk:p225": ("English (southern England)", "female", "vctk", "p225"), "p:vctk:p226": ("English (southern England)", "male", "vctk", "p226"),
    "p:vctk:p236": ("English (Manchester)", "female", "vctk", "p236"), "p:vctk:p227": ("English (Cumbria)", "male", "vctk", "p227"),
    "p:vctk:p234": ("Scottish", "female", "vctk", "p234"), "p:vctk:p252": ("Scottish", "male", "vctk", "p252"),
    "p:vctk:p253": ("Welsh", "female", "vctk", "p253"),
    "p:vctk:p266": ("Irish", "female", "vctk", "p266"), "p:vctk:p245": ("Irish", "male", "vctk", "p245"),
    "p:vctk:p340": ("Irish", "female", "vctk", "p340"), "p:vctk:p298": ("Irish", "male", "vctk", "p298"),
    "p:vctk:p238": ("Northern Irish", "female", "vctk", "p238"), "p:vctk:p292": ("Northern Irish", "male", "vctk", "p292"),
    "p:vctk:p248": ("Indian", "female", "vctk", "p248"), "p:vctk:p251": ("Indian", "male", "vctk", "p251"),
    "p:vctk:p376": ("Indian", "male", "vctk", "p376"),
    "p:vctk:p314": ("South African", "female", "vctk", "p314"), "p:vctk:p347": ("South African", "male", "vctk", "p347"),
    "p:vctk:p336": ("South African", "female", "vctk", "p336"), "p:vctk:p323": ("South African", "female", "vctk", "p323"),
    "p:vctk:p326": ("Australian", "male", "vctk", "p326"), "p:vctk:p374": ("Australian", "male", "vctk", "p374"),
    "p:vctk:p335": ("New Zealand", "female", "vctk", "p335"),
    # CMU ARCTIC
    "p:arctic:awb": ("Scottish", "male", "arctic", "awb"), "p:arctic:jmk": ("Canadian", "male", "arctic", "jmk"),
    "p:arctic:ksp": ("Indian", "male", "arctic", "ksp"), "p:arctic:slt": ("American", "female", "arctic", "slt"),
    "p:arctic:bdl": ("American", "male", "arctic", "bdl"),
    # single voices
    "p:alba": ("Scottish", "female", "alba", ""), "p:nem": ("English (northern England)", "male", "nem", ""),
    "p:sef": ("English (southern England)", "female", "sef", ""), "p:cori": ("English (southern England)", "female", "cori", ""),
    "p:john": ("American", "male", "john", ""), "p:kristin": ("American", "female", "kristin", ""),
    # L2-ARCTIC: English spoken by people whose first language is another (non-commercial use only)
    "p:l2:SKA": ("Arabic speaker", "female", "l2", "SKA"), "p:l2:ABA": ("Arabic speaker", "male", "l2", "ABA"),
    "p:l2:LXC": ("Chinese (Mandarin) speaker", "female", "l2", "LXC"), "p:l2:BWC": ("Chinese (Mandarin) speaker", "male", "l2", "BWC"),
    "p:l2:SVBI": ("Hindi speaker", "female", "l2", "SVBI"), "p:l2:RRBI": ("Hindi speaker", "male", "l2", "RRBI"),
    "p:l2:HJK": ("Korean speaker", "female", "l2", "HJK"), "p:l2:HKK": ("Korean speaker", "male", "l2", "HKK"),
    "p:l2:NJS": ("Spanish speaker", "female", "l2", "NJS"), "p:l2:EBVS": ("Spanish speaker", "male", "l2", "EBVS"),
    "p:l2:PNV": ("Vietnamese speaker", "female", "l2", "PNV"), "p:l2:HQTV": ("Vietnamese speaker", "male", "l2", "HQTV"),
}


def _label(vid: str, accent: str, gender: str, model: str, speaker: str) -> str:
    n = sum(1 for k, v in _P.items() if v[0] == accent and v[1] == gender and list(_P).index(k) <= list(_P).index(vid))
    return f"{accent}, {gender} {n}"


VOICE_INFO: dict[str, dict] = {   # every voice: accent, gender, engine, licence, whether it's for non-commercial use only
    **{k: {"accent": "American" if k[0] == "a" else "English (UK)", "gender": "female" if k[1] == "f" else "male",
           "engine": "kokoro", "licence": "Kokoro-82M, Apache-2.0", "noncommercial": False,
           "about": KOKORO[k][2][0].upper() + KOKORO[k][2][1:] + ".", "good_for": KOKORO[k][3]} for k in VOICES},
    **{k: {"accent": a, "gender": g, "engine": "piper", "model": m, "speaker": s, "licence": PIPER_MODELS[m][1],
           "noncommercial": m in NONCOMMERCIAL} for k, (a, g, m, s) in _P.items()},
}
VOICES.update({k: _label(k, *v) for k, v in _P.items()})


def voice_licence(voice: str) -> str:
    return VOICE_INFO.get(voice, {}).get("licence", VOICE_LICENCE)


def piper_bin() -> Path | None:
    for p in (settings.tools_dir / "piper" / "piper.exe", settings.tools_dir / "piper" / "piper"):
        if p.exists():
            return p
    return None


class PiperEngine:
    """Piper's own program, one run per voiceover: the script goes in on stdin, a WAV file comes out."""
    name = "piper"

    def _model(self, key: str) -> Path:
        return settings.piper_model_dir / f"{PIPER_MODELS[key][0]}.onnx"

    def status(self) -> tuple[bool, str]:
        if not piper_bin():
            return False, "The Piper voice program isn't on this computer yet (run scripts/setup-voices.ps1)"
        if not self.voices():
            return False, "No Piper voices on this computer yet (run scripts/setup-voices.ps1)"
        return True, ""

    def voices(self) -> list[str]:
        have = {k for k in PIPER_MODELS if self._model(k).exists() and self._model(k).with_suffix(".onnx.json").exists()}
        return [k for k, v in _P.items() if v[2] in have and (settings.voice_noncommercial or v[2] not in NONCOMMERCIAL)]

    def speak(self, text, voice, speed, out_wav):
        import json
        import wave
        exe = piper_bin()
        if not exe or voice not in self.voices():
            raise EngineUnavailable("That voice isn't on this computer")
        _, _, key, speaker = _P[voice]
        model = self._model(key)
        args = [str(exe), "--model", str(model), "--output_file", str(out_wav), "--length_scale", f"{1 / max(0.5, min(2.0, speed)):.3f}"]
        if speaker:
            ids = json.loads(model.with_suffix(".onnx.json").read_text(encoding="utf-8")).get("speaker_id_map", {})
            if speaker not in ids:
                raise EngineUnavailable("That voice isn't in its voice file")
            args += ["--speaker", str(ids[speaker])]
        r = subprocess.run(args, input=" ".join(text.split()).encode("utf-8"), capture_output=True, timeout=600,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 or not out_wav.exists():
            raise RuntimeError(f"piper failed: {r.stderr.decode('utf-8', 'replace')[-300:]}")
        with wave.open(str(out_wav), "rb") as w:
            return w.getnframes() / float(w.getframerate())


class VoiceRouter:
    """Every voice, whichever engine makes it: ready when at least one engine is."""
    def __init__(self, kokoro, piper):
        self.engines = {"kokoro": kokoro, "piper": piper}
        self.name = "kokoro-82m+piper"

    def status(self) -> tuple[bool, str]:
        st = {k: e.status() for k, e in self.engines.items()}
        if any(ok for ok, _ in st.values()):
            return True, ""
        return False, st["piper"][1]

    def voices(self) -> list[str]:
        return [v for k, e in self.engines.items() if e.status()[0] for v in e.voices()]

    def speak(self, text, voice, speed, out_wav):
        e = self.engines[VOICE_INFO.get(voice, {}).get("engine", "kokoro")]
        self.name = getattr(e, "name", "voice")
        return e.speak(text, voice, speed, out_wav)


def sherpa_tts_bin() -> Path | None:
    for p in (settings.tools_dir / "sherpa" / "bin" / "sherpa-onnx-offline-tts.exe", settings.tools_dir / "sherpa" / "bin" / "sherpa-onnx-offline-tts"):
        if p.exists():
            return p
    return None


class KokoroEngine:
    """Kokoro-82M. On this PC it runs as sherpa-onnx's own program (data/tools/sherpa, with the voice pack in
    data/models/kokoro: model.onnx, voices.bin, tokens.txt and the US and UK word lists), one run per voiceover, so it
    needs no Python package. A GPU PC set up with scripts/setup-gpu.ps1 can use kokoro-onnx instead."""
    def __init__(self):
        self._k = None
        self._lock = threading.Lock()
        self.name = "kokoro-82m"

    def _sherpa(self) -> dict[str, Path] | None:
        d, exe = settings.voice_model_dir, sherpa_tts_bin()
        f = {"exe": exe, "model": d / "model.onnx", "voices": d / "voices.bin", "tokens": d / "tokens.txt",
             "us": d / "lexicon-us-en.txt", "gb": d / "lexicon-gb-en.txt"}
        return f if exe and all(p.exists() for p in f.values()) else None

    def _files(self) -> tuple[Path, Path]:
        d = settings.voice_model_dir
        return d / "kokoro-v1.0.onnx", d / "voices-v1.0.bin"

    def status(self) -> tuple[bool, str]:
        if self._sherpa():
            return True, ""
        model, voices = self._files()
        if not (model.exists() and voices.exists()):
            return False, "No voice model on this computer yet (run scripts/setup-voices.ps1)"
        try:
            import kokoro_onnx  # noqa: F401
        except ImportError as e:
            return False, f"The voice software is not installed ({e.name}); run scripts/setup-voices.ps1"
        return True, ""

    def _load(self):
        if self._k is None:
            ok, why = self.status()
            if not ok:
                raise EngineUnavailable(why)
            from kokoro_onnx import Kokoro
            model, voices = self._files()
            self._k = Kokoro(str(model), str(voices))
        return self._k

    def voices(self) -> list[str]:
        return [k for k, v in VOICE_INFO.items() if v["engine"] == "kokoro"]

    def speak(self, text, voice, speed, out_wav):
        import os
        import wave
        if voice not in KOKORO:
            raise EngineUnavailable("That voice isn't on this computer")
        f = self._sherpa()
        if f:
            from . import speechtext
            lex = f["us"] if voice[0] == "a" else f["gb"]
            said, extra = speechtext.prepare(text, lex)
            if not said.strip():
                raise ValueError("There are no words to say")
            lexicons = str(lex)
            if extra:
                more = out_wav.with_name("more-words.txt")
                more.write_text(speechtext.extra_lexicon(extra), encoding="utf-8")
                lexicons = f"{more},{lex}"
            args = [str(f["exe"]), f"--kokoro-model={f['model']}", f"--kokoro-voices={f['voices']}", f"--kokoro-tokens={f['tokens']}",
                    f"--kokoro-lexicon={lexicons}", f"--num-threads={max(1, min(8, (os.cpu_count() or 2) - 1))}",
                    f"--sid={KOKORO[voice][1]}", f"--kokoro-length-scale={1 / max(0.5, min(2.0, speed)):.3f}",
                    f"--output-filename={out_wav}", said]
            r = subprocess.run(args, capture_output=True, timeout=1800, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode != 0 or not out_wav.exists():
                raise RuntimeError(f"kokoro failed: {r.stderr.decode('utf-8', 'replace')[-300:]}")
            with wave.open(str(out_wav), "rb") as w:
                return w.getnframes() / float(w.getframerate())
        import numpy as np
        with self._lock:
            k = self._load()
            samples, rate = k.create(text, voice=voice, speed=speed, lang="en-us" if voice.startswith("a") else "en-gb")
        pcm = (np.clip(np.asarray(samples, dtype=np.float32), -1, 1) * 32767).astype("<i2")
        with wave.open(str(out_wav), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(int(rate))
            w.writeframes(pcm.tobytes())
        return len(pcm) / float(rate)


# ---------------------------------------------------------------- voice clean-up
class CleanEngine(Protocol):
    name: str

    def status(self) -> tuple[bool, str]: ...

    def clean(self, in_wav: Path, out_dir: Path) -> Path:
        """Takes a 48 kHz WAV; returns the cleaned WAV's path (inside out_dir)."""


def deep_filter_bin() -> Path | None:
    if settings.deepfilter_bin and Path(settings.deepfilter_bin).exists():
        return Path(settings.deepfilter_bin)
    for p in sorted(settings.tools_dir.glob("deep-filter*.exe")) + sorted(settings.tools_dir.glob("deep-filter*")):
        if p.is_file():
            return p
    return None


class DeepFilterEngine:
    name = "deepfilternet3"

    def status(self) -> tuple[bool, str]:
        if not deep_filter_bin():
            return False, "The voice clean-up program isn't on this computer yet (run scripts/setup-gpu.ps1)"
        return True, ""

    def clean(self, in_wav, out_dir):
        exe = deep_filter_bin()
        if not exe:
            raise EngineUnavailable(self.status()[1])
        r = subprocess.run([str(exe), "-o", str(out_dir), str(in_wav)], capture_output=True, timeout=3 * 3600)
        out = out_dir / in_wav.name
        if r.returncode != 0 or not out.exists():
            log.error("deep-filter failed: %s", (r.stderr or b"")[-500:].decode(errors="replace"))
            raise RuntimeError("The clean-up program stopped with an error")
        return out


_voice: VoiceEngine | None = None
_clean: CleanEngine | None = None


def get_voice() -> VoiceEngine:
    global _voice
    _voice = _voice or VoiceRouter(KokoroEngine(), PiperEngine())
    return _voice


def get_clean() -> CleanEngine:
    global _clean
    _clean = _clean or DeepFilterEngine()
    return _clean


# ---------------------------------------------------------------- worker (one job at a time, both kinds)
_q: "queue.Queue[str]" = queue.Queue()
_started = False
_start_lock = threading.Lock()


def enqueue(job_id: str) -> None:
    global _started
    _q.put(job_id)
    with _start_lock:
        if not _started:
            threading.Thread(target=_loop, name="aiaudio", daemon=True).start()
            _started = True


def _loop() -> None:
    from . import audiojobs
    while True:
        jid = _q.get()
        try:
            audiojobs.run(jid)
        except Exception:  # noqa: BLE001
            log.exception("AI audio job crashed for %s", jid)


def timed(fn, *a):
    t0 = time.monotonic()
    res = fn(*a)
    return res, round(time.monotonic() - t0, 1)
