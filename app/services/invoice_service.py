"""PDF invoice generation with fpdf2 (pure Python, works on Render without system libraries)."""
from fpdf import FPDF

BRAND = (62, 44, 32)       # dark brown
MUTED = (125, 112, 100)
LINE = (226, 216, 202)


def _money(value):
    # Core PDF fonts cannot render the rupee sign, so "Rs." is used in the PDF.
    return f"Rs. {value:,.2f}"


def _latin(text):
    return (text or "").encode("latin-1", "replace").decode("latin-1")


class _InvoicePDF(FPDF):
    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 10, "Nook & Nest - thoughtful furniture for the way you live. This is a computer-generated invoice.",
                  align="C")


def build_invoice(order):
    pdf = _InvoicePDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()
    pdf.set_margins(15, 15, 15)

    # Header
    pdf.set_font("Times", "B", 24)
    pdf.set_text_color(*BRAND)
    pdf.cell(100, 12, "NOOK & NEST")
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 12, "INVOICE", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*MUTED)
    pdf.cell(100, 5, "Online furniture store")
    pdf.cell(0, 5, f"Invoice for order {order.order_number}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(100, 5, "")
    pdf.cell(0, 5, f"Date: {order.created_at:%d %b %Y}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)
    pdf.set_draw_color(*LINE)
    pdf.line(15, pdf.get_y(), 195, pdf.get_y())
    pdf.ln(5)

    # Billing / order info
    pdf.set_text_color(*BRAND)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(95, 6, "Ship to")
    pdf.cell(0, 6, "Order details", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(40, 40, 40)
    y = pdf.get_y()
    pdf.multi_cell(90, 5, _latin(f"{order.customer_name}\n{order.shipping_address}\nPhone: {order.phone}\n{order.email}"))
    left_end = pdf.get_y()
    pdf.set_xy(110, y)
    pdf.multi_cell(85, 5, _latin(
        f"Status: {order.status_label}\nPayment: {order.payment_method.upper()} ({order.payment_status})"
        + (f"\nCoupon: {order.coupon_code}" if order.coupon_code else "")))
    pdf.set_y(max(left_end, pdf.get_y()) + 6)

    # Items table
    pdf.set_fill_color(245, 239, 230)
    pdf.set_text_color(*BRAND)
    pdf.set_font("Helvetica", "B", 9)
    widths = (90, 25, 15, 50)
    for text, width, align in zip(("Item", "Unit price", "Qty", "Amount"), widths, ("L", "R", "C", "R")):
        pdf.cell(width, 8, text, border="B", align=align, fill=True)
    pdf.ln()
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(40, 40, 40)
    for item in order.items:
        name = _latin(item.product_name + (f"  ({item.sku})" if item.sku else ""))
        pdf.cell(widths[0], 8, name[:60], border="B")
        pdf.cell(widths[1], 8, _money(item.unit_price), border="B", align="R")
        pdf.cell(widths[2], 8, str(item.quantity), border="B", align="C")
        pdf.cell(widths[3], 8, _money(item.line_total), border="B", align="R", new_x="LMARGIN", new_y="NEXT")

    # Totals
    pdf.ln(3)
    rows = [("Subtotal", order.subtotal)]
    if order.discount_amount:
        rows.append((f"Discount ({order.coupon_code})", -order.discount_amount))
    rows.append(("Shipping", order.shipping_fee))
    for label, value in rows:
        pdf.cell(130, 6, label, align="R")
        pdf.cell(50, 6, _money(value) if value >= 0 else "- " + _money(-value), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(*BRAND)
    pdf.cell(130, 9, "Total", align="R")
    pdf.cell(50, 9, _money(order.total_amount), align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(8)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 4, "Prices are inclusive of applicable taxes. For questions about this order, "
                         "reply via the contact page quoting your order number.")
    return bytes(pdf.output())
