"""Picture files in the form that the models take."""

import cv2
import numpy as np

PNG_START = b"\x89PNG\r\n\x1a\n"
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_FILE_BYTES = 40 * 1024 * 1024  # Larger picture files are not fetched from the container.
MAX_SIDE = 2400  # Pixels. A full page of small print stays readable, for about 4,000 tokens.


def as_jpeg(picture: np.ndarray, quality: int = 92) -> bytes:
    return cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


def _on_white(data: bytes) -> tuple[np.ndarray | None, bool]:
    """The upright picture on a white background, and whether anything in it was transparent."""
    if not data:
        return None, False
    stored = np.frombuffer(data, np.uint8)
    try:
        picture = cv2.imdecode(stored, cv2.IMREAD_COLOR)  # Turned as the photo itself asks for.
        if picture is not None and not data.startswith(b"\xff\xd8"):
            layers = cv2.imdecode(stored, cv2.IMREAD_UNCHANGED)
            if layers is not None and layers.shape[2:] == (4,) and layers.dtype == np.uint8 and layers[..., 3].min() < 255:
                # What is transparent is often stored as black, like the ink on it.
                ink = layers[..., 3:] / 255
                return (layers[..., :3] * ink + 255 * (1 - ink)).round().astype(np.uint8), True
    except cv2.error:
        return None, False
    return picture, False


def decoded(data: bytes) -> np.ndarray | None:
    return _on_white(data)[0]


def sendable(data: bytes) -> bytes | None:
    """A usual PNG or JPEG file as it is, any other picture as a JPEG. None if it is not readable."""
    png = data.startswith(PNG_START) and data.endswith(b"IEND\xaeB`\x82")
    jpeg = data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")
    usual = (png or jpeg) and len(data) <= MAX_IMAGE_BYTES
    picture, transparent = _on_white(data)
    if picture is None:
        return data if usual else None
    side = max(picture.shape[:2])
    # The models do not turn a photo by its Exif data, and a transparent background can become black.
    if usual and side <= MAX_SIDE and not transparent and not (jpeg and b"Exif\0\0" in data[:65536]):
        return data
    if side > MAX_SIDE:
        scale = MAX_SIDE / side
        picture = cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return as_jpeg(picture)
