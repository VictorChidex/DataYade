"""Built-in starter templates: ready-made project layouts (frame size, tracks, placeholder titles and section markers).
They hold no media, so they cost nothing to keep; a new project made from one is an ordinary project."""
from fastapi import APIRouter, Depends

from .deps import current_user
from .models import User
from .timeline import Timeline


def _text(cid, start, dur, content, size, position, *, box=False, outline=0, shadow=3, offset_y=0.0, fade=0.3):
    return {"id": cid, "start": start, "duration": dur, "fade_in": fade, "fade_out": fade,
            "text": {"content": content, "size": size, "position": position, "box": box,
                     "outline": outline, "shadow": shadow, "offset_y": offset_y}}


def _doc(w, h, texts, markers, audio_tracks=1):
    tracks = [{"id": "V1", "kind": "video", "clips": []}]
    tracks += [{"id": f"A{i + 1}", "kind": "audio", "clips": []} for i in range(audio_tracks)]
    tracks.append({"id": "T1", "kind": "text", "clips": texts})
    return {"version": 1, "width": w, "height": h, "fps": 30, "tracks": tracks,
            "markers": [{"t": t, "label": label} for t, label in markers]}


STARTERS: dict[str, dict] = {
    "short": {
        "label": "Vertical short (Shorts, Reels, TikTok)",
        "description": "1080×1920, 30 s: a hook title for the first 3 seconds and a follow card at the end.",
        "document": _doc(1080, 1920, [
            _text("hook", 0, 3, "Your hook goes here", 96, "top", outline=6, offset_y=0.08),
            _text("cta", 27, 3, "Follow for more", 80, "center", box=True, shadow=0),
        ], [(0, "Hook"), (3, "Main part"), (27, "Call to action")]),
    },
    "youtube": {
        "label": "YouTube video",
        "description": "1920×1080: a title card, a name lower third and an end screen, with chapter markers.",
        "document": _doc(1920, 1080, [
            _text("title", 0, 4, "Video title", 110, "center", outline=4),
            _text("lower", 5, 5, "Your name · Your channel", 48, "bottom", box=True, shadow=0, offset_y=-0.06),
            _text("end", 56, 4, "Thanks for watching", 90, "center", outline=4),
        ], [(0, "Intro"), (5, "Main part"), (56, "Outro")]),
    },
    "podcast": {
        "label": "Podcast episode",
        "kind": "audio",
        "description": "1920×1080 with two audio tracks (host and guest): an episode title card and segment markers.",
        "document": _doc(1920, 1080, [
            _text("title", 0, 6, "Episode 1: Episode title", 84, "center", box=True, shadow=0),
            _text("guest", 6, 6, "With: Guest name", 52, "bottom", box=True, shadow=0, offset_y=-0.06),
        ], [(0, "Intro"), (6, "Conversation"), (60, "Wrap-up")], audio_tracks=2),
    },
    "square": {
        "label": "Square post",
        "description": "1080×1080, 15 s: a headline at the top and a caption line at the bottom.",
        "document": _doc(1080, 1080, [
            _text("headline", 0, 15, "Headline", 88, "top", outline=5, offset_y=0.05, fade=0),
            _text("caption", 0, 15, "One line about this post", 48, "bottom", box=True, shadow=0, offset_y=-0.05, fade=0),
        ], [(0, "Start")]),
    },
}

for _k, _s in STARTERS.items():
    # every starter must be a valid timeline (fails at import, so tests catch it); store it with every default filled in,
    # as the editor saves documents (it reads speed, volume and so on from each clip)
    _s["document"] = Timeline.model_validate(_s["document"]).model_dump(mode="json")

router = APIRouter(tags=["projects"])


@router.get("/starters")
def list_starters(user: User = Depends(current_user)):
    """The built-in starter templates for the "New project" form, with their timeline (for the form's preview picture)."""
    return [{"key": k, "label": s["label"], "description": s["description"], "kind": s.get("kind", "video"),
             "width": s["document"]["width"], "height": s["document"]["height"], "document": s["document"]} for k, s in STARTERS.items()]
