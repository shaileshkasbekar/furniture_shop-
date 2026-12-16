"""Payment abstraction.

Only Cash on Delivery is enabled: it is a real payment method that needs no card data.
To add an online gateway (e.g. Razorpay or Stripe in their official *test/sandbox* mode),
subclass ``PaymentProvider``, implement the three methods using the gateway SDK, verify
webhook signatures server-side, and register the class in ``PROVIDERS``. Card details must
never touch this server — use the gateway's hosted checkout.
"""
from app.models import Payment, PaymentStatus


class PaymentProvider:
    code = None
    label = None
    description = None

    def initiate(self, order):
        """Create the Payment row (and, for gateways, the remote payment intent)."""
        raise NotImplementedError

    def mark_paid(self, payment, reference=None):
        raise NotImplementedError

    def cancel(self, payment):
        raise NotImplementedError


class CashOnDeliveryProvider(PaymentProvider):
    code = "cod"
    label = "Cash / UPI on delivery"
    description = "Pay the delivery partner when your furniture arrives."

    def initiate(self, order):
        payment = Payment(provider=self.code, amount=order.total_amount, currency="INR",
                          status=PaymentStatus.PENDING)
        order.payments.append(payment)
        order.payment_status = PaymentStatus.PENDING
        return payment

    def mark_paid(self, payment, reference=None):
        payment.status = PaymentStatus.PAID
        payment.provider_reference = reference or payment.provider_reference
        payment.order.payment_status = PaymentStatus.PAID

    def cancel(self, payment):
        if payment.status == PaymentStatus.PAID:
            payment.status = PaymentStatus.REFUNDED
            payment.order.payment_status = PaymentStatus.REFUNDED
        else:
            payment.status = PaymentStatus.CANCELLED
            payment.order.payment_status = PaymentStatus.CANCELLED


PROVIDERS = {CashOnDeliveryProvider.code: CashOnDeliveryProvider}


def get_provider(code):
    provider_cls = PROVIDERS.get(code)
    if provider_cls is None:
        raise ValueError("Unsupported payment method.")
    return provider_cls()


def available_methods():
    return [(cls.code, cls.label, cls.description) for cls in PROVIDERS.values()]
