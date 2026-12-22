"""Spending guard: no single user, and no runaway month, can run up uncontrolled cost.

- Spending limit (on by default): once this month's projected cost passes the budget (DY_COST_BUDGET_USD at the
  configured rates), new heavy work is refused. Work already running continues. With no rates configured (local
  machine, everything $0) it never blocks.
- Emergency stop (admin switch): stops exports, live broadcasts, recordings and queued transcriptions now, and refuses
  new ones until an admin resumes.

Heavy work = exports, transcription, live broadcasts and recordings: the things that cost CPU, GPU, egress or bandwidth.
Uploads, editing and playback are never blocked (people must still reach and delete their files)."""
import logging
import time
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import costs
from .config import settings
from .models import Asset, AuditLog, PlatformState

log = logging.getLogger("dataYade.guard")
KINDS = {"export": "exports", "transcription": "transcription", "broadcast": "live broadcasts", "recording": "recordings", "image": "AI pictures", "ai_audio": "AI audio jobs"}
_projection: dict = {}
PROJECTION_TTL = 60  # seconds: checking the budget on every request must stay cheap


def _get(db: Session, key: str) -> dict:
    row = db.get(PlatformState, key)
    return dict(row.value) if row else {}


def _put(db: Session, key: str, value: dict, user_id: str | None) -> None:
    row = db.get(PlatformState, key) or PlatformState(key=key)
    row.value, row.updated_by, row.updated_at = value, user_id, datetime.now(timezone.utc)
    db.add(row)


def emergency(db: Session) -> dict:
    e = _get(db, "emergency")
    return {"on": bool(e.get("on")), "reason": e.get("reason", ""), "at": e.get("at"), "by": e.get("by")}


def spend_limit_on(db: Session) -> bool:
    return bool(_get(db, "spend_limit").get("on", True))  # on unless an admin turned it off


def projection(db: Session, fresh: bool = False) -> dict:
    """This month's cost projection (the admin cost dashboard's figure), cached briefly."""
    now = time.time()
    if fresh or not _projection or now - _projection["at"] > PROJECTION_TTL:
        t = datetime.now(timezone.utc)
        start = costs.usage_mod.month_start(t)
        nxt = (start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1))
        activity = costs.month_activity(db, start, nxt, t)
        library = db.scalar(select(func.coalesce(func.sum(Asset.size), 0))) or 0
        _projection.update(at=now, data=costs.projection(activity, library / costs.GB, costs.rates(), settings.cost_budget_usd, t))
    return _projection["data"]


def blocked(db: Session) -> str:
    """Why new heavy work is refused right now, or '' if it isn't."""
    e = emergency(db)
    if e["on"]:
        return "an administrator has paused heavy work" + (f" ({e['reason']})" if e["reason"] else "")
    if spend_limit_on(db):
        p = projection(db)
        if p["state"] == "over":
            return f"this month's projected cost (${p['projected']:.2f}) has passed the budget (${p['budget']:.2f})"
    return ""


def check(db: Session, kind: str) -> None:
    why = blocked(db)
    if why:
        raise HTTPException(503, f"New {KINDS[kind]} are paused: {why}. Work already in progress carries on; try again later.")


def status(db: Session) -> dict:
    return {"emergency": emergency(db), "spend_limit": spend_limit_on(db), "projection": projection(db, fresh=True),
            "blocked": blocked(db), "alerts": alerts(db)}


# ---------- spending alerts ----------
def alert_percents() -> list[int]:
    out = set()
    for part in settings.cost_alert_percents.split(","):
        try:
            v = int(part.strip())
        except ValueError:
            continue
        if 1 <= v <= 1000:
            out.add(v)
    return sorted(out)


def alerts(db: Session, now: datetime | None = None) -> dict:
    """The alert thresholds and which have been sent this month."""
    month = (now or datetime.now(timezone.utc)).strftime("%Y-%m")
    st = _get(db, "spend_alerts")
    mine = st.get("month") == month
    return {"percents": alert_percents(), "sent": st.get("sent", []) if mine else [], "last": st.get("last") if mine else None}


def check_alerts(db: Session, now: datetime | None = None) -> list[int]:
    """Email every admin once a month when the projection crosses each alert threshold. Returns the thresholds newly
    crossed (one email names the highest). No rates or no budget: nothing to measure, no alert."""
    from . import mailer
    from .models import User
    now = now or datetime.now(timezone.utc)
    p = projection(db, fresh=True)
    if p["state"] == "no_rates" or p["budget"] <= 0:
        return []
    pct = p["projected"] / p["budget"] * 100
    state = alerts(db, now)
    new = [t for t in state["percents"] if pct >= t and t not in state["sent"]]
    if not new:
        return []
    top = max(new)
    subject = f"DataYade: expected cost this month is {pct:.0f}% of the budget"
    limit = ("The spending limit is on, so new exports, transcriptions, broadcasts and recordings are paused."
             if spend_limit_on(db) and p["state"] == "over" else
             "The spending limit is on: new heavy work pauses once the projection passes the budget." if spend_limit_on(db) else
             "The spending limit is off: nothing pauses work when the budget is passed.")
    body = (f"This month's expected cost is ${p['projected']:.2f} at the current pace, {pct:.0f}% of the ${p['budget']:.2f} "
            f"budget (alert at {top}%).\n\n{limit}\n\nDetails and the emergency stop: {settings.app_url}/admin\n")
    admins = list(db.scalars(select(User.email).where(User.is_admin.is_(True))))
    for email in admins:
        mailer.send(email, subject, body)
    last = {"percent": top, "projected": p["projected"], "budget": p["budget"], "at": now.isoformat(), "admins": len(admins)}
    _put(db, "spend_alerts", {"month": now.strftime("%Y-%m"), "sent": sorted(state["sent"] + new), "last": last}, None)
    db.add(AuditLog(actor_id=None, action="guard.spend_alert", detail={"thresholds": new, **last}))
    db.commit()
    log.warning("spend alert: %.0f%% of budget (thresholds %s, %d admins emailed)", pct, new, len(admins))
    return new


def start_alert_loop():
    """Check the alerts every few minutes in a daemon thread (single process; move to the scheduler when scaling out)."""
    import threading
    from .db import SessionLocal
    stop = threading.Event()

    def run():
        while not stop.wait(max(1, settings.cost_alert_check_minutes) * 60):
            try:
                with SessionLocal() as db:
                    check_alerts(db)
            except Exception:  # noqa: BLE001
                log.exception("spend alert check failed")
    threading.Thread(target=run, name="spend-alerts", daemon=True).start()
    return stop


def set_spend_limit(db: Session, on: bool, user_id: str) -> None:
    _put(db, "spend_limit", {"on": on}, user_id)
    db.add(AuditLog(actor_id=user_id, action="guard.spend_limit", detail={"on": on}))
    db.commit()


def stop_everything(db: Session, user_id: str, reason: str) -> dict:
    """Emergency stop: switch on, then stop what is running. Returns what was stopped."""
    from . import jobs, livekit, recorder
    from .models import Broadcast, Job, Recording, Studio, Transcript

    _put(db, "emergency", {"on": True, "reason": reason, "at": datetime.now(timezone.utc).isoformat(), "by": user_id}, user_id)
    db.commit()  # refuse new work first, so nothing slips in while the rest is being stopped
    done = {"exports": 0, "broadcasts": 0, "recordings": 0, "transcriptions": 0, "errors": 0}
    for j in db.scalars(select(Job).where(Job.status.in_(("queued", "running")))).all():
        jobs.request_cancel(j.id)
        if j.status == "queued":
            j.status, j.error, j.finished_at = "cancelled", "Stopped by an administrator", datetime.now(timezone.utc)
        done["exports"] += 1
    t_now = datetime.now(timezone.utc)
    for b in db.scalars(select(Broadcast).where(Broadcast.status.in_(("starting", "live")))).all():
        s = db.get(Studio, b.studio_id)
        try:
            if b.egress_id and s:
                livekit.stop_stream(s.room_name, b.egress_id)
        except Exception:  # noqa: BLE001  keep going: the switch is on, the watcher won't restart it
            done["errors"] += 1
            log.exception("emergency stop: broadcast %s", b.id)
        b.status, b.ended_at, b.retry_at, b.error = "ended", t_now, None, "Stopped by an administrator"
        done["broadcasts"] += 1
    open_recs = []
    for r in db.scalars(select(Recording).where(Recording.status.in_(("starting", "recording", "paused")))).all():
        s = db.get(Studio, r.studio_id)
        if r.status == "paused":  # its last piece already ended; import what was recorded
            r.paused_s, r.paused_at = (r.paused_s or 0) + max(0.0, (t_now - (r.paused_at if r.paused_at.tzinfo else r.paused_at.replace(tzinfo=t_now.tzinfo))).total_seconds()), None
            r.status, r.ended_at = "processing", t_now
            open_recs.append(r.id)
            done["recordings"] += 1
            continue
        try:
            if r.egress_id and s:
                livekit.stop_stream(s.room_name, r.egress_id)
        except Exception:  # noqa: BLE001
            done["errors"] += 1
            log.exception("emergency stop: recording %s", r.id)
        r.status, r.ended_at = "processing", t_now  # what was recorded so far is still imported
        open_recs.append(r.id)
        done["recordings"] += 1
    for t in db.scalars(select(Transcript).where(Transcript.status == "queued")).all():
        t.status, t.error = "failed", "Stopped by an administrator"
        done["transcriptions"] += 1
    db.add(AuditLog(actor_id=user_id, action="guard.emergency_stop", detail={"reason": reason, **done}))
    db.commit()
    for rid in open_recs:
        recorder.finalize_later(rid)
    return done


def resume(db: Session, user_id: str) -> None:
    _put(db, "emergency", {"on": False}, user_id)
    db.add(AuditLog(actor_id=user_id, action="guard.resume"))
    db.commit()
