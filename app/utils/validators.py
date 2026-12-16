import re

from wtforms.validators import Regexp, ValidationError

PHONE = Regexp(r"^\+?[0-9][0-9\s-]{6,18}$", message="Enter a valid phone number.")
POSTAL = Regexp(r"^[A-Za-z0-9][A-Za-z0-9\s-]{2,11}$", message="Enter a valid PIN / postal code.")


def strong_password(_form, field):
    value = field.data or ""
    if len(value) < 8:
        raise ValidationError("Use at least 8 characters.")
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValidationError("Use a mix of letters and numbers.")
    if len(value) > 128:
        raise ValidationError("Password is too long.")


def strip_filter(value):
    return value.strip() if isinstance(value, str) else value


def lower_strip_filter(value):
    return value.strip().lower() if isinstance(value, str) else value
