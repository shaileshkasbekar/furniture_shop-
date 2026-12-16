"""Signed, expiring, single-use password reset tokens (no extra DB table needed).

The token embeds a fingerprint of the current password hash, so it stops working as soon
as the password is changed — i.e. each link can only be used once.
"""
import hashlib

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.extensions import db
from app.models import User

SALT = "nook-and-nest-password-reset"


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=SALT)


def _fingerprint(user):
    return hashlib.sha256(user.password_hash.encode()).hexdigest()[:16]


def generate_reset_token(user):
    return _serializer().dumps({"uid": user.id, "fp": _fingerprint(user)})


def verify_reset_token(token):
    try:
        data = _serializer().loads(token, max_age=current_app.config["PASSWORD_RESET_MAX_AGE"])
    except (BadSignature, SignatureExpired):
        return None
    user = db.session.get(User, data.get("uid"))
    if not user or not user.is_active or data.get("fp") != _fingerprint(user):
        return None
    return user
