import re
import secrets
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urljoin, urlparse

from flask import request

TWO_PLACES = Decimal("0.01")


def to_money(value):
    """Convert any number to a 2-dp Decimal."""
    if value is None:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def slugify(text, max_length=160):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    text = re.sub(r"[-\s_]+", "-", text)
    return text[:max_length].strip("-") or secrets.token_hex(4)


def unique_slug(model, base, exclude_id=None):
    """Return a slug unique within `model.slug`."""
    from app.extensions import db

    slug = slugify(base)
    candidate, n = slug, 2
    while True:
        query = db.select(model.id).where(model.slug == candidate)
        if exclude_id:
            query = query.where(model.id != exclude_id)
        if db.session.execute(query).first() is None:
            return candidate
        candidate = f"{slug}-{n}"
        n += 1


def is_safe_redirect(target):
    """Only allow redirects to this host (prevents open-redirect via ?next=)."""
    if not target:
        return False
    host_url = urlparse(request.host_url)
    redirect_url = urlparse(urljoin(request.host_url, target))
    return redirect_url.scheme in ("http", "https") and host_url.netloc == redirect_url.netloc


def safe_int(value, default=None, minimum=None, maximum=None):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    if minimum is not None and number < minimum:
        return default
    if maximum is not None and number > maximum:
        number = maximum
    return number


def safe_decimal(value, default=None):
    try:
        if value in (None, ""):
            return default
        number = Decimal(str(value))
        if not number.is_finite() or number < 0:
            return default
        return number
    except Exception:  # decimal.InvalidOperation and friends
        return default
