"""Delete inquiries (and their private attachment files) past the retention period.

python -m scripts.purge_inquiries                       # dry run, uses INQUIRY_RETENTION_DAYS
python -m scripts.purge_inquiries --older-than-days 365 # dry run for an explicit age
python -m scripts.purge_inquiries --older-than-days 365 --execute

Dry run is the default: nothing is deleted without --execute. With no age given and
INQUIRY_RETENTION_DAYS unset, retention is off and the script does nothing.
"""

from __future__ import annotations

import argparse
import sys

from app.core.config import settings
from app.db.session import get_session_factory
from app.services.inquiry_service import purge_older_than
from app.storage import get_storage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # type: ignore[union-attr]
    parser.add_argument("--older-than-days", type=int, default=settings.inquiry_retention_days)
    parser.add_argument("--execute", action="store_true", help="actually delete (default: dry run)")
    args = parser.parse_args(argv)
    if args.older_than_days is None:
        print(
            "Retention is off (INQUIRY_RETENTION_DAYS unset, no --older-than-days). Nothing to do."
        )
        return 0
    if args.older_than_days < 1:
        parser.error("--older-than-days must be at least 1")
    with get_session_factory()() as session:
        inquiries, attachments = purge_older_than(
            session, get_storage(), days=args.older_than_days, execute=args.execute
        )
    verb = "Deleted" if args.execute else "Would delete (dry run)"
    print(
        f"{verb}: {inquiries} inquiries, {attachments} attachments "
        f"older than {args.older_than_days} days."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
