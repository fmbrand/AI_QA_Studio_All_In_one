"""Grant or revoke super admin (who may change installation settings such as the AI model).

    uv run python scripts/superadmin.py you@example.com            # grant
    uv run python scripts/superadmin.py you@example.com --revoke   # revoke
    uv run python scripts/superadmin.py --list

Run on the server: only someone with shell access can create a super admin, never the web app.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.database.session import get_session_factory  # noqa: E402
from app.models import User  # noqa: E402
from app.services import auth  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("email", nargs="?")
    parser.add_argument("--revoke", action="store_true")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    with get_session_factory()() as db:
        if args.list or not args.email:
            for u in db.execute(select(User).where(User.is_superadmin)).scalars():
                print(u.email)
            return 0
        user = auth.find_user_by_email(db, args.email)
        if user is None:
            print(f"No user with email {args.email}", file=sys.stderr)
            return 1
        user.is_superadmin = not args.revoke
        db.commit()
        print(f"{user.email} is {'no longer ' if args.revoke else ''}a super admin")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
