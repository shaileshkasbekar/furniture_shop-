from flask_wtf import FlaskForm
from wtforms import BooleanField, EmailField, PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length

from app.utils.validators import lower_strip_filter, strip_filter, strong_password


class RegisterForm(FlaskForm):
    first_name = StringField("First name", filters=[strip_filter], validators=[DataRequired(), Length(max=80)])
    last_name = StringField("Last name", filters=[strip_filter], validators=[Length(max=80)])
    email = EmailField("Email address", filters=[lower_strip_filter],
                       validators=[DataRequired(), Email(check_deliverability=False), Length(max=255)])
    password = PasswordField("Password", validators=[DataRequired(), strong_password])
    confirm = PasswordField("Confirm password",
                            validators=[DataRequired(), EqualTo("password", message="Passwords do not match.")])
    submit = SubmitField("Create account")


class LoginForm(FlaskForm):
    email = EmailField("Email address", filters=[lower_strip_filter],
                       validators=[DataRequired(), Email(check_deliverability=False), Length(max=255)])
    password = PasswordField("Password", validators=[DataRequired(), Length(max=128)])
    remember = BooleanField("Keep me signed in")
    submit = SubmitField("Sign in")


class ForgotPasswordForm(FlaskForm):
    email = EmailField("Email address", filters=[lower_strip_filter],
                       validators=[DataRequired(), Email(check_deliverability=False), Length(max=255)])
    submit = SubmitField("Send reset link")


class ResetPasswordForm(FlaskForm):
    password = PasswordField("New password", validators=[DataRequired(), strong_password])
    confirm = PasswordField("Confirm new password",
                            validators=[DataRequired(), EqualTo("password", message="Passwords do not match.")])
    submit = SubmitField("Update password")
