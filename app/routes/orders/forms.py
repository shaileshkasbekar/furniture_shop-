from flask_wtf import FlaskForm
from wtforms import BooleanField, RadioField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, Optional

from app.utils.validators import PHONE, POSTAL, strip_filter

NEW_ADDRESS = 0


class CheckoutForm(FlaskForm):
    address_id = SelectField("Deliver to", coerce=int, validators=[Optional()])
    full_name = StringField("Full name", filters=[strip_filter], validators=[Optional(), Length(max=120)])
    phone = StringField("Phone", filters=[strip_filter], validators=[Optional(), PHONE])
    line1 = StringField("Address line 1", filters=[strip_filter], validators=[Optional(), Length(max=200)])
    line2 = StringField("Address line 2 (optional)", filters=[strip_filter], validators=[Optional(), Length(max=200)])
    city = StringField("City", filters=[strip_filter], validators=[Optional(), Length(max=80)])
    state = StringField("State", filters=[strip_filter], validators=[Optional(), Length(max=80)])
    postal_code = StringField("PIN code", filters=[strip_filter], validators=[Optional(), POSTAL])
    country = StringField("Country", filters=[strip_filter], default="India", validators=[Optional(), Length(max=60)])
    save_address = BooleanField("Save this address to my account", default=True)
    payment_method = RadioField("Payment method", validators=[DataRequired()])
    notes = TextAreaField("Delivery notes (optional)", filters=[strip_filter], validators=[Optional(), Length(max=500)])
    submit = SubmitField("Place order")

    NEW_ADDRESS_FIELDS = ("full_name", "phone", "line1", "city", "state", "postal_code")

    def validate(self, extra_validators=None):
        ok = super().validate(extra_validators)
        if self.address_id.data in (None, NEW_ADDRESS):
            for name in self.NEW_ADDRESS_FIELDS:
                field = getattr(self, name)
                if not field.data:
                    field.errors = list(field.errors) + ["This field is required."]
                    ok = False
        return ok


class CancelOrderForm(FlaskForm):
    reason = StringField("Reason (optional)", filters=[strip_filter], validators=[Optional(), Length(max=255)])
    submit = SubmitField("Cancel order")
