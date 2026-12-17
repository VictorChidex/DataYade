"""Content-based file type detection (never trust the client's extension/MIME)."""

def sniff(head: bytes) -> tuple[str, str, str] | None:
    """Return (media_type, mime, ext) or None if unsupported."""
    if head[4:8] == b"ftyp":
        return ("video", "video/mp4", "mp4")
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return ("video", "video/webm", "webm")
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return ("image", "image/png", "png")
    if head[:3] == b"\xff\xd8\xff":
        return ("image", "image/jpeg", "jpg")
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return ("image", "image/gif", "gif")
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ("image", "image/webp", "webp")
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return ("audio", "audio/wav", "wav")
    if head[:3] == b"ID3" or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return ("audio", "audio/mpeg", "mp3")
    if head[:4] == b"OggS":
        return ("audio", "audio/ogg", "ogg")
    if head[:4] == b"fLaC":
        return ("audio", "audio/flac", "flac")
    return None
