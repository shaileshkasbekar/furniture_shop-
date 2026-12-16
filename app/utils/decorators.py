from functools import wraps

from flask import abort
from flask_login import current_user


def admin_required(view):
    """Allow only signed-in administrators. Anonymous users go to login; customers get 403."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            from flask import redirect, request, url_for
            return redirect(url_for("auth.login", next=request.full_path))
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped
