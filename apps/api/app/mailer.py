"""Outgoing email behind one function. Dev writes each message to data/outbox/ (free, no account); smtp sends for real."""
import json
import logging
import smtplib
import time
from email.message import EmailMessage

from .config import settings

log = logging.getLogger("dy.mail")


def send(to: str, subject: str, body: str) -> None:
    try:
        if settings.mail_backend == "smtp" and settings.smtp_host:
            m = EmailMessage()
            m["From"], m["To"], m["Subject"] = settings.mail_from, to, subject
            m.set_content(body)
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as s:
                s.starttls()
                if settings.smtp_user:
                    s.login(settings.smtp_user, settings.smtp_password)
                s.send_message(m)
        else:
            settings.outbox_dir.mkdir(parents=True, exist_ok=True)
            f = settings.outbox_dir / f"{int(time.time() * 1000)}-{abs(hash(to)) % 10**6}.json"
            f.write_text(json.dumps({"to": to, "subject": subject, "body": body}, indent=2), encoding="utf-8")
        log.info("mail sent subject=%r", subject)  # never log recipient or body (they contain secrets)
    except Exception:
        log.exception("mail delivery failed subject=%r", subject)
