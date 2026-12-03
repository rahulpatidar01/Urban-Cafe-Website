"""Image uploads: Cloudinary when configured, otherwise local disk (development only – cloud disks are ephemeral)."""
import hashlib
import os
import secrets
import time
import urllib.parse
import urllib.request
import json

from flask import current_app, url_for

from utils.http import ApiError

ALLOWED = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
MAX_BYTES = 5 * 1024 * 1024


def _sniff(data):
    if data[:3] == b"\xff\xd8\xff": return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n": return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP": return "image/webp"
    if data[:4] == b"GIF8": return "image/gif"
    return None


def save_image(file_storage, folder="urban-cafe"):
    data = file_storage.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ApiError("Image must be 5 MB or smaller", 413)
    mime = _sniff(data)
    if mime not in ALLOWED:
        raise ApiError("Only JPG, PNG, WEBP or GIF images are allowed", 415)
    c = current_app.config
    if c.get("CLOUDINARY_CLOUD_NAME") and c.get("CLOUDINARY_API_KEY") and c.get("CLOUDINARY_API_SECRET"):
        return _cloudinary(data, mime, folder, c)
    d = c["UPLOAD_DIR"]
    os.makedirs(d, exist_ok=True)
    name = secrets.token_hex(12) + ALLOWED[mime]
    with open(os.path.join(d, name), "wb") as f:
        f.write(data)
    return {"url": url_for("public.uploaded_file", name=name, _external=True), "storage": "local"}


def _cloudinary(data, mime, folder, c):
    ts = str(int(time.time()))
    to_sign = f"folder={folder}&timestamp={ts}{c['CLOUDINARY_API_SECRET']}"
    sig = hashlib.sha1(to_sign.encode()).hexdigest()
    boundary = "----uc" + secrets.token_hex(8)
    fields = {"api_key": c["CLOUDINARY_API_KEY"], "timestamp": ts, "folder": folder, "signature": sig}
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="upload{ALLOWED[mime]}"\r\nContent-Type: {mime}\r\n\r\n'.encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(f"https://api.cloudinary.com/v1_1/{c['CLOUDINARY_CLOUD_NAME']}/image/upload", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            res = json.loads(r.read().decode())
        return {"url": res["secure_url"], "storage": "cloudinary"}
    except Exception as e:  # noqa
        current_app.logger.error("Cloudinary upload failed: %s", e)
        raise ApiError("Image upload failed", 502)
