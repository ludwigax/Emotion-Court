"""
Image upload handler.
"""

import io
import uuid
from pathlib import Path

from fastapi import File, HTTPException, UploadFile

from ..config import config


async def handle_image_upload(file: UploadFile = File(...)) -> dict:
    """
    Handle image upload, validate, resize, and save.

    Args:
        file: The uploaded file

    Returns:
        Dict with 'path' key containing the URL path to the saved image

    Raises:
        HTTPException: If validation fails
    """
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Only image uploads are supported.")

    raw = await file.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Image too large (max 10MB).")

    try:
        from PIL import Image

        img = Image.open(io.BytesIO(raw))
        img.load()
    except Exception as e:
        raise HTTPException(status_code=400, detail="Invalid image.") from e

    # Downscale to max(w,h) <= 512
    img.thumbnail((512, 512))
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    elif img.mode == "L":
        img = img.convert("RGB")

    # Ensure uploads directory exists
    config.uploads_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{uuid.uuid4().hex}.jpg"
    out_path = config.uploads_dir / filename
    img.save(out_path, format="JPEG", quality=85, optimize=True)

    return {"path": f"/uploads/{filename}"}
