from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, EqualTo, Length, Optional

from app.utils.validators import PHONE, POSTAL, strip_filter, strong_password


class ProfileForm(FlaskForm):
    first_name = StringField("First name", filters=[strip_filter], validators=[DataRequired(), Length(max=80)])
    last_name = StringField("Last name", filters=[strip_filter], validators=[Optional(), Length(max=80)])
    phone = StringField("Phone", filters=[strip_filter], validators=[Optional(), PHONE])
    submit = SubmitField("Save profile")


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField("Current password", validators=[DataRequired(), Length(max=128)])
    password = PasswordField("New password", validators=[DataRequired(), strong_password])
    confirm = PasswordField("Confirm new password",
                            validators=[DataRequired(), EqualTo("password", message="Passwords do not match.")])
    submit = SubmitField("Change password")


class AddressForm(FlaskForm):
    label = StringField("Label", filters=[strip_filter], default="Home", validators=[DataRequired(), Length(max=40)])
    full_name = StringField("Full name", filters=[strip_filter], validators=[DataRequired(), Length(max=120)])
    phone = StringField("Phone", filters=[strip_filter], validators=[DataRequired(), PHONE])
    line1 = StringField("Address line 1", filters=[strip_filter], validators=[DataRequired(), Length(max=200)])
    line2 = StringField("Address line 2 (optional)", filters=[strip_filter], validators=[Optional(), Length(max=200)])
    city = StringField("City", filters=[strip_filter], validators=[DataRequired(), Length(max=80)])
    state = StringField("State", filters=[strip_filter], validators=[DataRequired(), Length(max=80)])
    postal_code = StringField("PIN code", filters=[strip_filter], validators=[DataRequired(), POSTAL])
    country = StringField("Country", filters=[strip_filter], default="India", validators=[DataRequired(), Length(max=60)])
    is_default = BooleanField("Make this my default address")
    submit = SubmitField("Save address")
