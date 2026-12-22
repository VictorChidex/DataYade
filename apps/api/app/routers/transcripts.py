from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import captionfmt, guard, highlights, postcopy, transcribe, usage
from ..config import settings
from ..db import get_db
from ..deps import current_user, require_role
from ..models import Asset, AuditLog, Project, Transcript, User
from ..timeline import Timeline

router = APIRouter(prefix="/workspaces/{workspace_id}/assets/{asset_id}/transcript", tags=["transcripts"])


class SegIn(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str = Field(max_length=500)


class SegmentsIn(BaseModel):
    segments: list[SegIn] = Field(max_length=5000)


def out(t: Transcript) -> dict:
    return {"id": t.id, "asset_id": t.asset_id, "status": t.status, "progress": t.progress, "language": t.language,
            "engine": t.engine, "duration": t.duration, "segments": t.segments if t.status == "ready" else [],
            "edited": t.edited, "error": t.error, "updated_at": t.updated_at}


def _asset(db, user, workspace_id, asset_id, role) -> Asset:
    require_role(db, user, workspace_id, role)
    a = db.get(Asset, asset_id)
    if not a or a.workspace_id != workspace_id:
        raise HTTPException(404, "Asset not found")
    return a


def _get(db, a) -> Transcript | None:
    return db.query(Transcript).filter(Transcript.asset_id == a.id).first()


@router.post("", status_code=202)
def start(workspace_id: str, asset_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _asset(db, user, workspace_id, asset_id, "editor")
    if a.media_type not in ("video", "audio") or not a.meta.get("has_audio", a.media_type == "audio"):
        raise HTTPException(422, "This file has no audio to transcribe")
    if settings.transcribe_engine != "whisper":
        raise HTTPException(503, "Transcription is turned off on this server")
    if (a.meta.get("duration") or 0) > settings.transcribe_max_minutes * 60:
        raise HTTPException(422, f"Too long: the limit is {settings.transcribe_max_minutes} minutes")
    t = _get(db, a)
    if t and t.status in ("queued", "running"):
        raise HTTPException(409, "Already transcribing")
    ok, why = usage.transcription_room(db, workspace_id, a.meta.get("duration") or 0)
    if not ok:
        raise HTTPException(402, why)
    guard.check(db, "transcription")
    if not t:
        t = Transcript(asset_id=a.id, workspace_id=workspace_id, requested_by=user.id)
        db.add(t)
    t.status, t.progress, t.error, t.segments, t.words, t.edited, t.requested_by = "queued", 0.0, "", [], [], False, user.id
    db.add(AuditLog(actor_id=user.id, action="transcript.start", detail={"asset": a.id}))
    db.commit()
    transcribe.enqueue(t.id)
    return out(t)


@router.get("")
def get(workspace_id: str, asset_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _asset(db, user, workspace_id, asset_id, "viewer")
    t = _get(db, a)
    if not t:
        raise HTTPException(404, "No transcript yet")
    return out(t)


@router.put("")
def save(workspace_id: str, asset_id: str, body: SegmentsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Save corrected captions. Order and overlaps are fixed up so the result is always a clean timeline."""
    a = _asset(db, user, workspace_id, asset_id, "editor")
    t = _get(db, a)
    if not t or t.status != "ready":
        raise HTTPException(409, "No finished transcript to edit")
    limit = (t.duration or a.meta.get("duration") or 0) + 1
    clean, prev_end = [], 0.0
    for s in sorted(body.segments, key=lambda x: x.start):
        text = " ".join(s.text.split())
        start, end = max(s.start, prev_end), min(s.end, limit)
        if not text or end - start < 0.05:
            continue
        clean.append({"id": len(clean), "start": round(start, 2), "end": round(end, 2), "text": text})
        prev_end = end
    t.segments, t.edited = clean, True
    db.add(AuditLog(actor_id=user.id, action="transcript.edit", detail={"asset": a.id}))
    db.commit()
    return out(t)


@router.delete("", status_code=204)
def remove(workspace_id: str, asset_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _asset(db, user, workspace_id, asset_id, "editor")
    t = _get(db, a)
    if t:
        db.delete(t)
        db.commit()


@router.get("/fillers")
def fillers(workspace_id: str, asset_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Hesitation sounds ("um", "uh", ...) with their time ranges in the source, for one-click removal in the editor."""
    a = _asset(db, user, workspace_id, asset_id, "viewer")
    t = _get(db, a)
    if not t or t.status != "ready":
        raise HTTPException(404, "No finished transcript")
    found = transcribe.find_fillers(t.words or [])
    return {"fillers": found, "has_word_timings": bool(t.words), "removable_seconds": round(sum(f["end"] - f["start"] for f in found), 2)}


@router.get("/words")
def words(workspace_id: str, asset_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Spoken words with their times in the source ([start, end, word]), hesitation sounds left out: for word-by-word
    captions. `edited` says the caption text was changed by hand, which the word list does not follow."""
    a = _asset(db, user, workspace_id, asset_id, "viewer")
    t = _get(db, a)
    if not t or t.status != "ready":
        raise HTTPException(404, "No finished transcript")
    ws = [w for w in (t.words or []) if len(w) == 3 and w[1] > w[0] and str(w[2]).strip() and not transcribe.is_filler(str(w[2]))]
    return {"words": ws, "edited": t.edited}


@router.get("/highlights")
def find_highlights(workspace_id: str, asset_id: str, count: int = 5, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Stretches of 15-60 s that could stand alone as short clips, best first, each with the reasons it scored well.
    Rule-based (see app/highlights.py): runs here, no AI service."""
    a = _asset(db, user, workspace_id, asset_id, "viewer")
    t = _get(db, a)
    if not t or t.status != "ready":
        raise HTTPException(404, "No finished transcript")
    found = highlights.find(t.segments or [], count=max(1, min(count, 10)), words=t.words or None)
    for h in found:
        h["copy"] = postcopy.suggest(h["text"])
    return {"highlights": found}


@router.get("/copy")
def copy_ideas(workspace_id: str, asset_id: str, start: float = 0, end: float | None = None,
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Title, description and hashtag ideas for the whole recording or a stretch of it (start/end in seconds into the
    source), written from the transcript as corrected. Rules, no AI service: drafts to edit before posting."""
    a = _asset(db, user, workspace_id, asset_id, "viewer")
    t = _get(db, a)
    if not t or t.status != "ready":
        raise HTTPException(404, "No finished transcript")
    segs = [s for s in (t.segments or []) if s.get("end", 0) > start and (end is None or s.get("start", 0) < end)]
    return postcopy.suggest(" ".join(str(s.get("text", "")).strip() for s in segs))


class ClipIn(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    shape: str = Field(default="vertical", pattern="^(vertical|original)$")
    captions: bool = True


@router.post("/highlights/project", status_code=201)
def highlight_project(workspace_id: str, asset_id: str, body: ClipIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A new project holding just this stretch: vertical 1080x1920 (picture cropped to fill) or the source's own shape,
    with the transcript's captions for it on a text track."""
    a = _asset(db, user, workspace_id, asset_id, "editor")
    dur_src = float((a.meta or {}).get("duration") or 0)
    start, end = body.start, min(body.end, dur_src) if dur_src else body.end
    if end - start < 1 or end - start > 600:
        raise HTTPException(422, "A clip must be between 1 second and 10 minutes long")
    t = _get(db, a)
    video = a.media_type == "video" and (a.meta or {}).get("width")
    vertical = body.shape == "vertical"
    W, H = (1080, 1920) if vertical else (int((a.meta or {}).get("width") or 1920), int((a.meta or {}).get("height") or 1080))
    length = round(end - start, 3)
    main = {"id": "h1", "asset_id": a.id, "start": 0, "duration": length, "in_point": round(start, 3), "speed": 1, "volume": 1, "muted": False}
    if video and vertical:
        main["fx"] = {"fit": "cover"}
    tracks = [{"id": "V1", "kind": "video", "clips": [main] if video else []},
              {"id": "A1", "kind": "audio", "clips": [] if video else [main]}]
    if body.captions and t and t.status == "ready":
        caps = []
        # short lines from the word timings (only the words inside the clip); whole caption segments only without them
        lines = highlights.phrases([w for w in (t.words or []) if len(w) == 3 and not transcribe.is_filler(str(w[2]))], start, end) \
            if t.words and not t.edited else [s for s in (t.segments or []) if s["end"] > start and s["start"] < end]
        for i, sg in enumerate(lines):
            s0, s1 = max(sg["start"], start), min(sg["end"], end)
            text = str(sg.get("text", "")).strip()
            if s1 - s0 > 0.2 and text:
                caps.append({"id": f"c{i}", "start": round(s0 - start, 3), "duration": round(s1 - s0, 3), "in_point": 0,
                             "text": {"content": highlights.wrap(text, 20 if vertical else 40)[:500], "size": 44 if vertical else 48, "position": "bottom",
                                      "offset_y": -0.12 if vertical else 0.0}})
        if caps:
            tracks.append({"id": "T1", "kind": "text", "clips": caps})
    doc = {"version": 1, "width": W, "height": H, "fps": 30, "tracks": tracks}
    Timeline.model_validate(doc)
    m, s_ = divmod(int(start), 60)
    p = Project(workspace_id=workspace_id, name=f"{a.filename.rsplit('.', 1)[0][:110]} - highlight {m}:{s_:02d}"
                + (" (vertical)" if vertical else ""), kind="video", document=doc)
    db.add(p)
    db.commit()
    return {"id": p.id, "name": p.name}


@router.get("/{fmt}")
def export(workspace_id: str, asset_id: str, fmt: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if fmt not in ("srt", "vtt"):
        raise HTTPException(404, "Unknown format")
    a = _asset(db, user, workspace_id, asset_id, "viewer")
    t = _get(db, a)
    if not t or t.status != "ready":
        raise HTTPException(404, "No finished transcript")
    body = captionfmt.srt(t.segments) if fmt == "srt" else captionfmt.vtt(t.segments)
    stem = "".join(ch for ch in a.filename.rsplit(".", 1)[0] if ch.isalnum() or ch in " -_")[:80].strip() or "captions"
    return Response(body, media_type="application/x-subrip" if fmt == "srt" else "text/vtt; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{stem}.{fmt}"', "Cache-Control": "no-store",
                             "X-Content-Type-Options": "nosniff"})
