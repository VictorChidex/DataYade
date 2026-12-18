"""Grant or remove admin rights from the command line (there is deliberately no API for it):
    python -m app.admin grant someone@example.com
    python -m app.admin revoke someone@example.com
    python -m app.admin list"""
import sys

from sqlalchemy import func, select

from .db import SessionLocal
from .models import AuditLog, User


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("grant", "revoke", "list") or (argv[0] != "list" and len(argv) != 2):
        print(__doc__)
        return 2
    with SessionLocal() as db:
        if argv[0] == "list":
            for u in db.scalars(select(User).where(User.is_admin.is_(True)).order_by(User.email)):
                print(u.email)
            return 0
        u = db.scalar(select(User).where(func.lower(User.email) == argv[1].strip().lower()))
        if not u:
            print(f"No account with the email {argv[1]}")
            return 1
        u.is_admin = argv[0] == "grant"
        db.add(AuditLog(actor_id=None, action=f"admin.{argv[0]}ed_from_cli", detail={"user": u.id}))
        db.commit()
        print(f"{u.email} is {'now' if u.is_admin else 'no longer'} an admin")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
