from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    """Naive UTC timestamp (DATETIME columns in MySQL/TiDB and SQLite carry no timezone)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TimestampMixin:
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


# Monetary values: fixed-point decimal, never float.
Money = db.Numeric(12, 2)
