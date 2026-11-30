"""One place for "now" in UTC, as text. Every saved time looks like 2026-11-30T10:21:16Z."""
from datetime import datetime, timedelta, timezone


def utc_stamp(hours_ago=0):
    t = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")
