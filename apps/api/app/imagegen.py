"""Pictures from a text prompt, made on this machine's NVIDIA GPU with Stable Diffusion 1.5 (diffusers).

Nothing is downloaded or sent anywhere by the server: the model folder is put in place once by
scripts/setup-gpu.ps1 (see docs/GPU_PC_SETUP.md). Until then, or without a CUDA GPU, the feature reports
"not set up" and refuses jobs. One picture at a time on a background thread; the model stays loaded between pictures
(loading it from a hard drive takes tens of seconds). The model's own safety checker stays on.

The engine sits behind a small interface so a cloud provider could replace it later (with the owner's approval)."""
import hashlib
import io
import logging
import queue
import random
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Protocol

from sqlalchemy import select

from .config import settings
from .db import SessionLocal
from .models import Asset, ImageJob, UsageEvent
from .storage import storage

log = logging.getLogger("dy.imagegen")
SIZES = {"square": (512, 512), "landscape": (768, 512), "portrait": (512, 768)}
LICENCE = "CreativeML OpenRAIL-M"


class EngineUnavailable(RuntimeError):
    pass


class Blocked(RuntimeError):
    """The model's safety checker flagged the picture."""


class Engine(Protocol):
    name: str

    def status(self) -> tuple[bool, str]:
        """(ready, why not), cheap enough to call on every page load: it must not load the model."""

    def generate(self, prompt: str, negative: str, width: int, height: int, steps: int, seed: int) -> bytes:
        """PNG bytes. Raises Blocked or EngineUnavailable."""


def _has_weights() -> bool:
    d = settings.image_model_dir
    return (d / "model_index.json").exists() and any((d / "unet").glob("*.safetensors"))


class DiffusersEngine:
    def __init__(self):
        self._pipe = None
        self._lock = threading.Lock()
        self.name = f"diffusers:{settings.image_model_dir.name}"
        self._checked: tuple[bool, str] | None = None

    def status(self) -> tuple[bool, str]:
        if not _has_weights():
            return False, "No image model on this computer yet (run scripts/setup-gpu.ps1 on a PC with an NVIDIA GPU)"
        if self._checked is None:
            try:
                import diffusers  # noqa: F401
                import torch
            except ImportError as e:
                return False, f"The image generation software is not installed ({e.name}); run scripts/setup-gpu.ps1"
            if not torch.cuda.is_available() and not settings.image_allow_cpu:
                self._checked = (False, "No NVIDIA GPU that PyTorch can use was found on this computer")
            else:
                self._checked = (True, "")
        return self._checked

    def _load(self):
        if self._pipe is None:
            ok, why = self.status()
            if not ok:
                raise EngineUnavailable(why)
            import torch
            from diffusers import StableDiffusionPipeline
            gpu = torch.cuda.is_available()
            d = settings.image_model_dir
            fp16 = gpu and any((d / "unet").glob("*.fp16.safetensors"))
            pipe = StableDiffusionPipeline.from_pretrained(
                str(d), torch_dtype=torch.float16 if gpu else torch.float32, use_safetensors=True,
                local_files_only=True, **({"variant": "fp16"} if fp16 else {}))
            pipe = pipe.to("cuda" if gpu else "cpu")
            pipe.enable_attention_slicing()   # fits comfortably in 6 GB at 768 px
            pipe.set_progress_bar_config(disable=True)
            self._pipe = pipe
        return self._pipe

    def generate(self, prompt, negative, width, height, steps, seed):
        with self._lock:
            import torch
            pipe = self._load()
            g = torch.Generator(device=pipe.device).manual_seed(seed)
            out = pipe(prompt, negative_prompt=negative or None, width=width, height=height, num_inference_steps=steps,
                       guidance_scale=7.5, generator=g)
            if any(getattr(out, "nsfw_content_detected", None) or []):
                raise Blocked("The picture was blocked by the model's safety filter; try a different prompt")
            buf = io.BytesIO()
            out.images[0].save(buf, format="PNG")
            return buf.getvalue()


_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    _engine = _engine or DiffusersEngine()
    return _engine


# ---------------------------------------------------------------- worker
_q: "queue.Queue[str]" = queue.Queue()
_started = False
_start_lock = threading.Lock()


def enqueue(job_id: str) -> None:
    global _started
    _q.put(job_id)
    with _start_lock:
        if not _started:
            threading.Thread(target=_loop, name="imagegen", daemon=True).start()
            _started = True


def recover() -> None:
    """After a restart, unfinished pictures go back in the queue."""
    with SessionLocal() as db:
        for j in db.scalars(select(ImageJob).where(ImageJob.status.in_(("queued", "running")))).all():
            j.status = "queued"
            db.commit()
            enqueue(j.id)


def _loop() -> None:
    while True:
        jid = _q.get()
        try:
            run(jid)
        except Exception:  # noqa: BLE001
            log.exception("image generation crashed for %s", jid)


def new_seed() -> int:
    return random.randint(0, 2**31 - 1)


def run(job_id: str) -> None:
    from . import notify, quota
    with SessionLocal() as db:
        j = db.get(ImageJob, job_id)
        if not j or j.status not in ("queued", "running"):
            return
        j.status = "running"
        db.commit()
        eng = get_engine()
        t0 = time.monotonic()
        try:
            png = eng.generate(j.prompt, j.negative, j.width, j.height, j.steps, j.seed)
        except (Blocked, EngineUnavailable) as e:
            return _fail(db, j, str(e))
        except Exception as e:  # noqa: BLE001  out of GPU memory, a broken model folder...
            log.exception("image generation failed for %s", j.id)
            return _fail(db, j, f"The picture could not be made ({type(e).__name__})")
        j.seconds, j.engine = round(time.monotonic() - t0, 1), eng.name
        digest = hashlib.sha256(png).hexdigest()
        with quota.lock(j.workspace_id):
            asset = db.scalar(select(Asset).where(Asset.workspace_id == j.workspace_id, Asset.sha256 == digest))
            if not asset:
                try:
                    quota.check(db, j.workspace_id, len(png))
                except Exception:  # noqa: BLE001  HTTPException 402
                    return _fail(db, j, "Storage quota exceeded: free some space, then try again")
                key = f"{uuid.uuid4().hex}.png"
                storage.path(key).write_bytes(png)
                words = "-".join("".join(ch for ch in w if ch.isalnum()) for w in j.prompt.lower().split()[:6]).strip("-") or "picture"
                asset = Asset(workspace_id=j.workspace_id, uploader_id=j.user_id, filename=f"ai-{words[:60]}-{j.seed}.png", media_type="image",
                              mime="image/png", size=len(png), sha256=digest, storage_key=key, source="ai", tags=["ai"],
                              meta={"width": j.width, "height": j.height, "prompt": j.prompt, "seed": j.seed, "steps": j.steps,
                                    "model": eng.name, "licence": LICENCE})
                db.add(asset)
                db.add(UsageEvent(workspace_id=j.workspace_id, user_id=j.user_id, kind="storage.ai", quantity=len(png)))
                db.flush()
            db.add(UsageEvent(workspace_id=j.workspace_id, user_id=j.user_id, kind="image.generate", quantity=1))
            j.status, j.asset_id, j.finished_at = "ready", asset.id, datetime.now(timezone.utc)
            db.commit()
        notify.add(db, j.user_id, j.workspace_id, "image.ready", f"Your picture “{j.prompt[:80]}” is ready in the media library", "/dashboard")


def _fail(db, j: ImageJob, why: str) -> None:
    from . import notify
    j.status, j.error, j.finished_at = "failed", why[:300], datetime.now(timezone.utc)
    db.commit()
    notify.add(db, j.user_id, j.workspace_id, "image.failed", f"A picture could not be made: {why}"[:300], "/dashboard")
