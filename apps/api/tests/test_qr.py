"""QR codes: every code is decoded back with zxing-cpp (a real QR reader), from the exact PNG bytes the server sends."""
import struct
import zlib
from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest

from tests.test_stage import c, pushed, setup  # noqa: F401

zxingcpp = pytest.importorskip("zxingcpp", reason="zxing-cpp reads the codes back; pip install -r requirements.txt")
LINK = "http://localhost:3000/e/AbCdEfGhIjKl?ref=stream&x=1"


def read_png(data: bytes) -> np.ndarray:
    """Just enough PNG decoding for segno's output: greyscale, 1 or 8 bits, any of the five row filters."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    i, idat, ihdr = 8, b"", None
    while i < len(data):
        n, kind = struct.unpack(">I4s", data[i:i + 8])
        body = data[i + 8:i + 8 + n]
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
        i += 12 + n
    w, h, depth, colour = ihdr[:4]
    assert colour == 0 and depth in (1, 8), ihdr
    raw, stride = zlib.decompress(idat), (w * depth + 7) // 8
    rows, prev, p = [], bytearray(stride), 0
    for _ in range(h):
        f, line = raw[p], bytearray(raw[p + 1:p + 1 + stride]); p += 1 + stride
        for x in range(stride):
            a = line[x - 1] if x else 0
            b, cc = prev[x], prev[x - 1] if x else 0
            pred = {0: 0, 1: a, 2: b, 3: (a + b) // 2, 4: min((a, b, cc), key=lambda v: (abs(a + b - cc - v), (a, b, cc).index(v)))}[f]
            line[x] = (line[x] + pred) & 0xFF
        rows.append(bytes(line)); prev = line
    if depth == 8:
        return np.frombuffer(b"".join(rows), dtype=np.uint8).reshape(h, w)
    bits = np.unpackbits(np.frombuffer(b"".join(rows), dtype=np.uint8).reshape(h, stride), axis=1)[:, :w]
    return (bits * 255).astype(np.uint8)


def scan(png: bytes) -> str:
    found = zxingcpp.read_barcodes(read_png(png))
    assert len(found) == 1 and found[0].format == zxingcpp.BarcodeFormat.QRCode, found
    return found[0].text


def test_codes_scan_back_to_the_same_link(c):  # noqa: F811
    from app import qr
    for link in (LINK, "https://example.test/" + "a" * 270):
        assert scan(qr.png(link)) == link
    h, *_ = setup(c, "qr1@x.com")
    r = c.get("/api/v1/qr", params={"d": LINK}, headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and scan(r.content) == LINK
    s = c.get("/api/v1/qr", params={"d": LINK, "format": "svg"}, headers=h)
    assert s.headers["content-type"].startswith("image/svg+xml") and b"<script" not in s.content and b"<svg" in s.content
    for bad in ("not a link", "javascript:alert(1)", "https://x.test/" + "a" * 300, "https://a b.test"):
        assert c.get("/api/v1/qr", params={"d": bad}, headers=h).status_code == 422, bad
    assert c.get("/api/v1/qr", params={"d": LINK}).status_code == 401


def test_two_step_setup_qr_scans_to_the_authenticator_link(c):  # noqa: F811
    """The 2FA setup reply carries a QR code an authenticator app reads; it holds the same otpauth:// link and key."""
    import base64
    from tests.signup import register
    h = {"Authorization": "Bearer " + register(c, json={"email": "qr-2fa@x.com", "password": "correct-horse-battery-1"}).json()["access_token"]}
    s = c.post("/api/v1/auth/2fa/setup", json={"password": "correct-horse-battery-1"}, headers=h).json()
    assert s["qr"].startswith("data:image/png;base64,")
    text = scan(base64.b64decode(s["qr"].split(",", 1)[1]))
    assert text == s["uri"] and text.startswith("otpauth://totp/DataYade:")
    q = parse_qs(urlparse(text).query)
    assert q["secret"] == [s["secret"]] and q["issuer"] == ["DataYade"]
    # the public QR maker still refuses it: a secret must never travel in a URL
    assert c.get("/api/v1/qr", params={"d": text}, headers=h).status_code == 422


def test_qr_on_the_stream(c, pushed):  # noqa: F811
    h, w, s, base = setup(c, "qr2@x.com")
    st = c.put(base + "/stage", headers=h, json={"qr": {"visible": True, "link": LINK, "label": "Scan to register", "pos": "tr", "size": 18}}).json()["state"]["qr"]
    assert st["link"] == LINK and st["label"] == "Scan to register" and st["url"].startswith("/qr/")
    u = urlparse(st["url"])
    img = c.get("/api/v1" + u.path, params={"d": parse_qs(u.query)["d"][0]})   # the stream page has no login
    assert img.status_code == 200 and scan(img.content) == LINK
    forged = c.get("/api/v1" + u.path, params={"d": "https://evil.test/"})
    assert forged.status_code == 404, "a signature covers exactly one link"
    assert c.put(base + "/stage", headers=h, json={"qr": {"visible": True, "link": "ftp://x"}}).status_code == 422
    assert c.put(base + "/stage", headers=h, json={"qr": {"visible": True, "link": ""}}).status_code == 422
    sent = c.put(base + "/stage", headers=h, json={"qr": {"link": LINK, "url": "http://evil.example/x.png"}}).json()["state"]["qr"]
    assert "evil" not in sent["url"], "a client-supplied url is never trusted"
    assert c.put(base + "/stage", headers=h, json={"qr": {"visible": False, "link": ""}}).json()["state"]["qr"]["url"] is None
