"""
Generates a scannable UPI-style payment QR code in memory (no file writes,
no external network calls). The person scans it, pays manually in their own
UPI app, then submits the transaction reference back into DEPLiB — which
lands as a pending SubscriptionRequest for an admin to verify.
"""
import io
import qrcode


def build_upi_uri(payee_upi_id, payee_name, amount_inr, note):
    # Real UPI intent URI in INR — scanning this in any UPI app (GPay, PhonePe,
    # Paytm, etc.) will prefill the payee, amount, and note automatically.
    from urllib.parse import quote
    return (
        f"upi://pay?pa={quote(payee_upi_id)}&pn={quote(payee_name)}"
        f"&am={amount_inr}&cu=INR&tn={quote(note)}"
    )


def generate_qr_png(data: str) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0A0E17", back_color="#E8ECF4")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()
