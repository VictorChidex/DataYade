"""Sign up the way a person does: ask, open the emailed link, get signed in (tests use the file outbox)."""
import json
import re

from app import mailer
from app.config import settings

_REAL_SEND = mailer.send  # some tests swap mailer.send to capture their own emails; sign-up still needs the file outbox

LINK = re.compile(r"/signup/([A-Za-z0-9_\-]{20,200})")


def emails_to(address: str) -> list[dict]:
    """Every outbox message to this address, oldest first."""
    out = []
    for f in sorted(settings.outbox_dir.glob("*.json")) if settings.outbox_dir.exists() else []:
        m = json.loads(f.read_text(encoding="utf-8"))
        if m["to"].lower() == address.lower():
            out.append(m)
    return out


def signup_link(address: str) -> str:
    for m in reversed(emails_to(address)):
        if (k := LINK.search(m["body"])):
            return k.group(1)
    raise AssertionError(f"no sign-up link was emailed to {address}")


def register(client, json: dict, headers: dict | None = None):
    """POST /auth/register, then the emailed link. Returns the signed-in response (201 + tokens)."""
    before = len(emails_to(json["email"]))
    swapped, mailer.send = mailer.send, _REAL_SEND
    try:
        r = client.post("/api/v1/auth/register", json=json, headers=headers)
    finally:
        mailer.send = swapped
    new = emails_to(json["email"])[before:]
    if r.status_code != 202 or not any(LINK.search(m["body"]) for m in new):
        return r  # 422 weak password, 429 rate limit, or the address already has an account (202, no link): the caller checks
    return client.post("/api/v1/auth/register/complete", json={"token": signup_link(json["email"])}, headers=headers)
