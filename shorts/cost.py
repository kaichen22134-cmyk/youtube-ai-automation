"""Fail-closed checks for the standard public Actions runner and free allowance."""

from datetime import date, datetime, timedelta
import os
import sys
from zoneinfo import ZoneInfo


def check_free_conditions(visibility, mode, confirmed_until, day):
    if visibility != "public":
        raise ValueError("FREE_GITHUB_UNCONFIRMED: verified public repository required for standard runner")
    if mode == "demo":
        return
    try:
        expires = date.fromisoformat(confirmed_until)
        if expires.isoformat() != confirmed_until:
            raise ValueError
    except ValueError:
        raise ValueError("FREE_QUOTA_UNCONFIRMED: set SHORTS_FREE_CONFIRMED_UNTIL after operator review") from None
    if not day <= expires <= day + timedelta(days=30):
        raise ValueError("FREE_QUOTA_UNCONFIRMED: review date has expired or is more than 30 days ahead")


if __name__ == "__main__":
    try:
        check_free_conditions(os.environ.get("REPO_VISIBILITY"), os.environ.get("MODE"),
                              os.environ.get("SHORTS_FREE_CONFIRMED_UNTIL", ""),
                              datetime.now(ZoneInfo("Asia/Taipei")).date())
    except ValueError as error:
        sys.exit(str(error))
    print("Free-use gate passed: standard public runner and applicable operator review")
