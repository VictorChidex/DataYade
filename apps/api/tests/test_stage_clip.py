"""A clip played on the stream: only this workspace's video/audio, signed for the login-free stream page, seekable."""
import subprocess
import tempfile
from datetime import datetime, timezone

from tests.test_bookends import FF
from tests.test_stage import PNG, c, pushed, setup, upload  # noqa: F401

_tmp = tempfile.mkdtemp()


def media(name, secs, audio_only=False):
    p = f"{_tmp}/{name}"
    args = [FF, "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=440:d={secs}"]
    args += ["-c:a", "libmp3lame"] if audio_only else ["-f", "lavfi", "-i", f"color=c=blue:s=64x36:r=10:d={secs}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
    subprocess.run(args + [p], check=True)
    return open(p, "rb").read()


def test_play_a_clip_on_the_stream(c, pushed):  # noqa: F811
    h, w, s, base = setup(c, "clip1@x.com")
    vid = upload(c, h, w, "intro.mp4", media("intro.mp4", 2), "video/mp4")
    now = datetime.now(timezone.utc).isoformat()
    r = c.put(base + "/stage", json={"clip": {"asset_id": vid, "visible": True, "started_at": now, "url": "https://evil.test/x.mp4", "duration": 999}}, headers=h)
    assert r.status_code == 200, r.text
    cl = r.json()["state"]["clip"]
    assert cl["visible"] and cl["kind"] == "video" and 1.9 < cl["duration"] < 2.2 and cl["name"] == "intro.mp4"
    assert cl["url"].startswith(f"/overlay/media/{vid}/") and "evil" not in cl["url"], "the server signs its own address"
    assert pushed[-1][1]["clip"]["url"] == cl["url"], "the room hears about it"
    # the stream page needs no login, and can seek (Range)
    whole = c.get("/api/v1" + cl["url"])
    assert whole.status_code == 200 and whole.headers["content-type"] == "video/mp4"
    part = c.get("/api/v1" + cl["url"], headers={"Range": "bytes=100-199"})
    assert part.status_code == 206 and len(part.content) == 100 and part.content == whole.content[100:200]
    # forged or swapped signatures fail; an image signature never opens a video
    assert c.get(f"/api/v1/overlay/media/{vid}/" + "0" * 32).status_code == 404
    img = upload(c, h, w, "logo.png", PNG, "image/png")
    logo_url = c.put(base + "/stage", json={"logo": {"asset_id": img}}, headers=h).json()["state"]["logo"]["url"]
    assert c.get("/api/v1/overlay/media/" + logo_url.split("/overlay/")[1]).status_code == 404
    # audio works too (a jingle), images and other workspaces' files don't, and visible needs a start time
    aud = upload(c, h, w, "jingle.mp3", media("jingle.mp3", 1, audio_only=True), "audio/mpeg")
    assert c.put(base + "/stage", json={"clip": {"asset_id": aud, "visible": True, "started_at": now}}, headers=h).json()["state"]["clip"]["kind"] == "audio"
    assert c.put(base + "/stage", json={"clip": {"asset_id": img, "visible": True, "started_at": now}}, headers=h).status_code == 422
    assert c.put(base + "/stage", json={"clip": {"asset_id": vid, "visible": True}}, headers=h).status_code == 422
    h2, w2, s2, base2 = setup(c, "clip2@x.com")
    assert c.put(base2 + "/stage", json={"clip": {"asset_id": vid, "visible": True, "started_at": now}}, headers=h2).status_code == 422
    # stopping keeps the choice but hides it
    off = c.put(base + "/stage", json={"clip": {"asset_id": vid, "visible": False}}, headers=h).json()["state"]["clip"]
    assert off["visible"] is False and off["url"]
