from flask import Blueprint

bp = Blueprint("cart", __name__)

from app.routes.cart import routes  # noqa: E402,F401
