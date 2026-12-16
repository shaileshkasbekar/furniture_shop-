import logging

from flask import current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db, limiter
from app.models import Role, User
from app.routes.auth import bp
from app.routes.auth.forms import ForgotPasswordForm, LoginForm, RegisterForm, ResetPasswordForm
from app.services import cart_service
from app.services.email_service import send_email
from app.utils.helpers import is_safe_redirect
from app.utils.tokens import generate_reset_token, verify_reset_token

log = logging.getLogger(__name__)


def _redirect_after_login(user):
    target = request.args.get("next")
    if target and is_safe_redirect(target):
        return redirect(target)
    return redirect(url_for("admin.dashboard") if user.is_admin else url_for("account.dashboard"))


def _find_user(email):
    return db.session.execute(db.select(User).where(User.email == email)).scalar_one_or_none()


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("account.dashboard"))
    form = RegisterForm()
    if form.validate_on_submit():
        if _find_user(form.email.data):
            form.email.errors.append("An account with this email already exists.")
        else:
            user = User(email=form.email.data, first_name=form.first_name.data,
                        last_name=form.last_name.data or "", role=Role.CUSTOMER)
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.commit()
            login_user(user)
            user.mark_login()
            db.session.commit()
            cart_service.merge_guest_cart_into_user(user)
            flash(f"Welcome to Nook & Nest, {user.first_name}!", "success")
            return _redirect_after_login(user)
    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard") if current_user.is_admin else url_for("account.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        user = _find_user(form.email.data)
        # Same message whether the email exists or not (no account enumeration)
        if user is None or not user.check_password(form.password.data):
            flash("Incorrect email or password.", "danger")
        elif not user.is_active:
            flash("This account has been disabled. Please contact support.", "danger")
        else:
            login_user(user, remember=form.remember.data)
            user.mark_login()
            db.session.commit()
            cart_service.merge_guest_cart_into_user(user)
            log.info("User %s signed in", user.id)
            flash(f"Welcome back, {user.first_name}.", "success")
            return _redirect_after_login(user)
    return render_template("auth/login.html", form=form, admin_login=request.args.get("admin") == "1")


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("main.index"))


@bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def forgot_password():
    form = ForgotPasswordForm()
    if form.validate_on_submit():
        user = _find_user(form.email.data)
        if user and user.is_active:
            token = generate_reset_token(user)
            link = url_for("auth.reset_password", token=token, _external=True)
            send_email(user.email, "Reset your Nook & Nest password",
                       f"Hello {user.first_name},\n\nUse this link to choose a new password. "
                       f"It expires in {current_app.config['PASSWORD_RESET_MAX_AGE'] // 60} minutes "
                       f"and can be used once:\n\n{link}\n\nIf you did not ask for this, ignore this email.")
        # Always the same response, so attackers cannot discover registered emails
        flash("If an account exists for that email, a reset link has been sent.", "info")
        return redirect(url_for("auth.login"))
    return render_template("auth/forgot_password.html", form=form)


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def reset_password(token):
    user = verify_reset_token(token)
    if user is None:
        flash("That reset link is invalid or has expired. Please request a new one.", "danger")
        return redirect(url_for("auth.forgot_password"))
    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        db.session.commit()
        if current_user.is_authenticated:
            logout_user()
        flash("Your password has been updated. Please sign in.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html", form=form)
