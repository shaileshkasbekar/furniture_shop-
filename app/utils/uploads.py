"""Validated image uploads for the admin product form.

Render's filesystem is ephemeral, so uploads are disabled in production by default
(ALLOW_LOCAL_UPLOADS=false). Use hosted image URLs there, or plug in object storage.
"""
import secrets
from pathlib import Path

from flask import current_app, url_for

# Magic numbers: the extension alone is never trusted.
SIGNATURES = {
    "jpg": [b"\xff\xd8\xff"],
    "jpeg": [b"\xff\xd8\xff"],
    "png": [b"\x89PNG\r\n\x1a\n"],
    "webp": [b"RIFF"],
}


class UploadError(ValueError):
    pass


def save_product_image(file_storage):
    if not current_app.config.get("ALLOW_LOCAL_UPLOADS"):
        raise UploadError("File uploads are disabled on this server. Please use an image URL instead.")
    if not file_storage or not file_storage.filename:
        raise UploadError("No file selected.")

    extension = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    if extension not in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]:
        raise UploadError("Only JPG, PNG and WEBP images are allowed.")

    head = file_storage.stream.read(16)
    file_storage.stream.seek(0)
    if not any(head.startswith(sig) for sig in SIGNATURES[extension]):
        raise UploadError("The file content does not match an image of that type.")
    if extension == "webp" and head[8:12] != b"WEBP":
        raise UploadError("The file content does not match a WEBP image.")

    folder = Path(current_app.config["UPLOAD_FOLDER"])
    folder.mkdir(parents=True, exist_ok=True)
    # Random server-side name: the user-supplied filename is never used on disk.
    filename = f"{secrets.token_hex(12)}.{'jpg' if extension == 'jpeg' else extension}"
    file_storage.save(folder / filename)
    return url_for("static", filename=f"uploads/{filename}")
