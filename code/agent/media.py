"""Media helpers: build Gemini parts for local images/videos."""
from __future__ import annotations

import mimetypes

from .data import DataStore

MAX_INLINE_BYTES = 19 * 1024 * 1024


def media_part(ds: DataStore, media_path: str):
    from google.genai import types
    p = ds.media_abspath(media_path)
    if p is None:
        raise FileNotFoundError(media_path)
    data = p.read_bytes()
    mime = mimetypes.guess_type(str(p))[0] or ("video/mp4" if p.suffix == ".mp4" else "image/jpeg")
    if len(data) > MAX_INLINE_BYTES:
        raise ValueError(f"{media_path} too large for inline upload ({len(data)} bytes)")
    return types.Part.from_bytes(data=data, mime_type=mime)


def split_paths(media_path: str | None) -> list[str]:
    """A carousel ad stores several image paths in one field, one per line."""
    return [x.strip() for x in (media_path or "").splitlines() if x.strip()]


def media_parts(ds: DataStore, media_path: str) -> list:
    """One Gemini part per file (carousel ads yield several image parts, in card order)."""
    return [media_part(ds, p) for p in split_paths(media_path)]
