import io
import secrets

from flask import current_app

from extensions import db


def new_token():
    return secrets.token_urlsafe(24)  # 192 bits, URL-safe, unguessable


def table_url(token):
    return f"{current_app.config['FRONTEND_URL']}/menu.html?table={token}"


def qr_png(token):
    try:
        import qrcode
    except ImportError:
        from utils.http import ApiError
        raise ApiError("The 'qrcode' package is not installed on the server (pip install qrcode[pil])", 500)
    img = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_Q, box_size=12, border=3)
    img.add_data(table_url(token))
    img.make(fit=True)
    buf = io.BytesIO()
    img.make_image(fill_color="#3b2417", back_color="white").save(buf, format="PNG")
    return buf.getvalue()
