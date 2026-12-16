from decimal import Decimal

from app.models.order import OrderStatus


def inr(value):
    """Format an amount as Indian rupees with Indian digit grouping (₹1,23,456)."""
    if value is None:
        value = 0
    amount = Decimal(str(value))
    negative = amount < 0
    amount = abs(amount)
    whole = int(amount)
    paise = int((amount - whole) * 100 + Decimal("0.5"))
    if paise == 100:
        whole, paise = whole + 1, 0
    digits = str(whole)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups) + "," + tail
    text = f"₹{digits}" + (f".{paise:02d}" if paise else "")
    return f"-{text}" if negative else text


def datetime_fmt(value, fmt="%d %b %Y, %I:%M %p"):
    return value.strftime(fmt) if value else ""


def date_fmt(value):
    return value.strftime("%d %b %Y") if value else ""


def status_label(value):
    return OrderStatus.label(value)


def status_badge(value):
    return {
        "pending": "badge-soft-warning",
        "confirmed": "badge-soft-info",
        "processing": "badge-soft-info",
        "shipped": "badge-soft-primary",
        "out_for_delivery": "badge-soft-primary",
        "delivered": "badge-soft-success",
        "cancelled": "badge-soft-danger",
        "paid": "badge-soft-success",
        "refunded": "badge-soft-secondary",
        "failed": "badge-soft-danger",
    }.get(value, "badge-soft-secondary")


def url_with(**changes):
    """URL of the current page with some query args changed (None removes an arg)."""
    from flask import request, url_for

    args = request.args.to_dict()
    for key, value in changes.items():
        if value is None or value == "":
            args.pop(key, None)
        else:
            args[key] = value
    return url_for(request.endpoint, **(request.view_args or {}), **args)


def register_filters(app):
    app.jinja_env.globals["url_with"] = url_with
    app.jinja_env.globals["OrderStatus"] = OrderStatus
    app.add_template_filter(inr, "inr")
    app.add_template_filter(datetime_fmt, "datetime")
    app.add_template_filter(date_fmt, "date")
    app.add_template_filter(status_label, "status_label")
    app.add_template_filter(status_badge, "status_badge")
