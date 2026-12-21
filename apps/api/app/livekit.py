"""Minimal LiveKit helpers: access tokens (HS256 JWT) and server-side admin calls (Twirp over HTTP)."""
import json
import time

import httpx
import jwt

from .config import settings


class LiveKitNotConfigured(RuntimeError):
    pass


def _need_keys() -> None:
    if not settings.livekit_key or len(settings.livekit_secret) < 32:
        raise LiveKitNotConfigured("LiveKit key/secret not configured (DY_LIVEKIT_KEY / DY_LIVEKIT_SECRET, secret >= 32 chars)")


def access_token(identity: str, name: str, room: str, *, admin: bool = False, publish_sources: list[str] | None = None,
                 can_publish: bool = True, ttl: int = 3600, metadata: dict | None = None, hidden: bool = False,
                 can_publish_data: bool = True) -> str:
    _need_keys()
    now = int(time.time())
    grant: dict = {"room": room, "roomJoin": True, "canSubscribe": True, "canPublishData": can_publish_data,
                   "canPublish": can_publish, "roomAdmin": admin}
    if hidden:
        grant["hidden"] = True  # an audience member: not listed to the others, so never put on the stage
    if can_publish and publish_sources is not None:
        grant["canPublishSources"] = publish_sources  # e.g. ["camera", "microphone"]
    claims = {"iss": settings.livekit_key, "sub": identity, "name": name, "nbf": now, "exp": now + ttl,
              "video": grant, "metadata": json.dumps(metadata or {})}
    return jwt.encode(claims, settings.livekit_secret, algorithm="HS256")


def _admin_headers(room: str) -> dict:
    _need_keys()
    now = int(time.time())
    t = jwt.encode({"iss": settings.livekit_key, "sub": "server", "nbf": now, "exp": now + 60,
                    "video": {"roomAdmin": True, "room": room, "roomList": True}}, settings.livekit_secret, algorithm="HS256")
    return {"Authorization": f"Bearer {t}", "Content-Type": "application/json"}


def _call(method: str, room: str, body: dict) -> dict:
    r = httpx.post(f"{settings.livekit_api_url}/twirp/livekit.RoomService/{method}", json=body,
                   headers=_admin_headers(room), timeout=5)
    r.raise_for_status()
    return r.json()


def list_participants(room: str) -> list[dict]:
    try:
        return _call("ListParticipants", room, {"room": room}).get("participants", [])
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:  # room does not exist yet / everyone left
            return []
        raise


def remove_participant(room: str, identity: str) -> None:
    _call("RemoveParticipant", room, {"room": room, "identity": identity})


def mute_track(room: str, identity: str, track_sid: str, muted: bool) -> None:
    _call("MutePublishedTrack", room, {"room": room, "identity": identity, "track_sid": track_sid, "muted": muted})


# ---- Egress (live output) ----
def _egress(method: str, room: str, body: dict) -> dict:
    _need_keys()
    now = int(time.time())
    t = jwt.encode({"iss": settings.livekit_key, "sub": "server", "nbf": now, "exp": now + 60,
                    "video": {"roomRecord": True, "room": room}}, settings.livekit_secret, algorithm="HS256")
    r = httpx.post(f"{settings.livekit_api_url}/twirp/livekit.Egress/{method}", json=body,
                   headers={"Authorization": f"Bearer {t}"}, timeout=20)
    if r.status_code >= 400:
        # LiveKit's error text can echo request fields; never forward it (it could contain a stream URL/key).
        raise EgressError(r.status_code)
    return r.json()


class EgressError(RuntimeError):
    def __init__(self, code: int):
        super().__init__(f"egress call failed ({code})")
        self.code = code


def start_stream(room: str, urls: list[str], layout: str, preset: str, custom_base_url: str = "") -> dict:
    body = {"room_name": room, "layout": layout, "preset": preset, "stream_outputs": [{"protocol": "RTMP", "urls": urls}]}
    if custom_base_url:
        body["custom_base_url"] = custom_base_url  # our own page renders the picture (scenes/overlays)
    return _egress("StartRoomCompositeEgress", room, body)


def start_recording(room: str, filepath: str, preset: str, custom_base_url: str = "") -> dict:
    """Record the composed picture to a file inside the egress container (filepath is container-side)."""
    body = {"room_name": room, "layout": "grid", "preset": preset, "file_outputs": [{"file_type": "MP4", "filepath": filepath, "disable_manifest": True}]}
    if custom_base_url:
        body["layout"] = "scene"
        body["custom_base_url"] = custom_base_url
    return _egress("StartRoomCompositeEgress", room, body)


def stop_stream(room: str, egress_id: str) -> dict:
    return _egress("StopEgress", room, {"egress_id": egress_id})


def list_egress(room: str, egress_id: str) -> list[dict]:
    return _egress("ListEgress", room, {"egress_id": egress_id, "room_name": room}).get("items", [])


def update_room_metadata(room: str, metadata: str) -> bool:
    """Push the stage state to everyone in the room (the stream page listens). False if the room doesn't exist yet."""
    try:
        _call("UpdateRoomMetadata", room, {"room": room, "metadata": metadata})
        return True
    except httpx.HTTPStatusError:
        return False


def delete_room(room: str) -> bool:
    """Close a room and disconnect everyone in it. Best effort: False if it doesn't exist or LiveKit is unreachable."""
    try:
        _call("DeleteRoom", room, {"room": room})
        return True
    except (httpx.HTTPError, RuntimeError):
        return False
