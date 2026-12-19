"""Manual cleanup utility for expired isolated demo sessions."""

from __future__ import annotations

import argparse

from app.db import SessionLocal
from app.demo.lifecycle import cleanup_expired_demo_sessions


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete expired BriefReady demo sessions and users.")
    parser.add_argument("--limit", type=int, default=100, help="Maximum number of expired demo users to delete")
    args = parser.parse_args()
    with SessionLocal() as db:
        deleted = cleanup_expired_demo_sessions(db, limit=args.limit)
        db.commit()
    print(f"Deleted {deleted} expired demo session(s).")


if __name__ == "__main__":
    main()
