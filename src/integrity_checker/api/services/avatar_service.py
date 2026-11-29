"""Avatar upload service — save user avatars to local filesystem.

Stores sanitized avatar files under ``data/avatars/{user_id}_{random}.{ext}``.
Validates MIME type, magic bytes, real image decoding via Pillow (stripping EXIF,
ICC profiles, and trailing polyglot payloads), and size (max 2MB, JPG/PNG/WEBP only).
"""

from __future__ import annotations

import io
import os
import secrets
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from integrity_checker.config import PROJECT_ROOT, is_test_runtime

_PILLOW_LIMIT_LOCK = threading.Lock()

ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp"}
MIME_TO_EXT = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
MIME_TO_PIL_FORMAT = {
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}
MAX_BYTES = 2 * 1024 * 1024  # 2MB
MAX_IMAGE_PIXELS = 25_000_000  # 25MP decompression-bomb guard
MAX_IMAGE_DIMENSION = 4096


class AvatarService:
    """Handle avatar file storage for users.

    Files are stored as ``data/avatars/{user_id}_{token}.{ext}`` after full
    Pillow decode + re-encode to strip EXIF/GPS metadata and polyglot payloads.
    Each user has at most one avatar — re-uploading deletes previous files.
    """

    def __init__(self, base_dir: Path | None = None, public_prefix: str = "/api/avatars") -> None:
        default_dir = (
            Path(tempfile.gettempdir()) / "integrity_checker_test_avatars"
            if is_test_runtime()
            else (PROJECT_ROOT / "data" / "avatars")
        )
        self.base_dir = (base_dir or default_dir).resolve()
        self.public_prefix = public_prefix.rstrip("/")
        self.base_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _matches_magic_bytes(content: bytes, mime: str) -> bool:
        """Verify that raw bytes match the declared image MIME type."""
        if mime == "image/png":
            return content.startswith(b"\x89PNG\r\n\x1a\n")
        if mime == "image/jpeg":
            return content.startswith(b"\xff\xd8\xff")
        if mime == "image/webp":
            return len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP"
        return False

    @staticmethod
    def _sanitize_and_reencode(content: bytes, mime: str) -> bytes:
        """Decode image with Pillow, guard against pixel bombs, and re-encode without EXIF/metadata."""
        pil_format = MIME_TO_PIL_FORMAT[mime]
        with _PILLOW_LIMIT_LOCK:
            prev_max_pixels = Image.MAX_IMAGE_PIXELS
            Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
            try:
                with Image.open(io.BytesIO(content)) as opened:
                    detected_fmt = (opened.format or "").upper()
                    if detected_fmt != pil_format:
                        raise ValueError(
                            f"Invalid image file: content does not match declared type '{mime}'"
                        )
                    width, height = opened.size
                    if (
                        width <= 0
                        or height <= 0
                        or width > MAX_IMAGE_DIMENSION
                        or height > MAX_IMAGE_DIMENSION
                        or (width * height) > MAX_IMAGE_PIXELS
                    ):
                        raise ValueError("Avatar image dimensions exceed allowed limits.")
                    # Apply EXIF orientation before stripping EXIF tags
                    oriented = ImageOps.exif_transpose(opened)
                    oriented.load()
                    if pil_format == "JPEG":
                        clean_img = oriented.convert("RGB")
                    elif oriented.mode in ("RGBA", "LA") or (
                        oriented.mode == "P" and "transparency" in oriented.info
                    ):
                        clean_img = oriented.convert("RGBA")
                    else:
                        clean_img = oriented.convert("RGB")

                    # Re-pack into a fresh Image instance with zero info/EXIF/ICC/comments
                    stripped = Image.frombytes(
                        clean_img.mode, clean_img.size, clean_img.tobytes()
                    )
                    out = io.BytesIO()
                    save_kwargs: dict[str, object] = {}
                    if pil_format == "JPEG":
                        save_kwargs["quality"] = 88
                        save_kwargs["optimize"] = True
                    elif pil_format == "WEBP":
                        save_kwargs["quality"] = 88
                    elif pil_format == "PNG":
                        save_kwargs["optimize"] = True
                    stripped.save(out, format=pil_format, **save_kwargs)
                    sanitized = out.getvalue()
            except ValueError:
                raise
            except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
                raise ValueError(f"Invalid or corrupted image file: {exc}") from exc
            finally:
                Image.MAX_IMAGE_PIXELS = prev_max_pixels

        if not sanitized or len(sanitized) > MAX_BYTES:
            raise ValueError("Sanitized avatar image exceeds maximum allowed size (2MB).")
        return sanitized

    def validate(self, mime: str, size: int, content: bytes | None = None) -> None:
        """Raise ValueError if the file is not acceptable."""
        if mime not in ALLOWED_MIME:
            raise ValueError(
                f"Unsupported image type '{mime}'. Allowed: {sorted(ALLOWED_MIME)}"
            )
        if size <= 0:
            raise ValueError("Avatar file is empty")
        if size > MAX_BYTES:
            raise ValueError(
                f"Avatar file too large ({size} bytes). Max size is {MAX_BYTES} bytes (2MB)"
            )
        if content is not None and not self._matches_magic_bytes(content, mime):
            raise ValueError(
                f"Invalid image file: content does not match declared type '{mime}'"
            )

    def _cleanup_user_avatars(self, user_id: int) -> None:
        """Remove any prior legacy ({user_id}.ext) or tokenized ({user_id}_*.ext) avatars."""
        for old_ext in MIME_TO_EXT.values():
            legacy_path = self.base_dir / f"{user_id}.{old_ext}"
            if legacy_path.exists():
                try:
                    legacy_path.unlink()
                except OSError:
                    pass
        for old_path in self.base_dir.glob(f"{user_id}_*.*"):
            if old_path.is_file():
                try:
                    old_path.unlink()
                except OSError:
                    pass

    def save(self, user_id: int, content: bytes, mime: str) -> str:
        """Validate, sanitize/re-encode, and save avatar bytes under an unguessable filename."""
        self.validate(mime, len(content), content)
        sanitized = self._sanitize_and_reencode(content, mime)
        ext = MIME_TO_EXT[mime]
        self._cleanup_user_avatars(user_id)
        filename = f"{user_id}_{secrets.token_hex(12)}.{ext}"
        target = self.base_dir / filename
        target.write_bytes(sanitized)
        return f"{self.public_prefix}/{filename}?v={int(time.time() * 1000)}"

    def delete(self, avatar_url: str | None) -> None:
        """Delete the file referenced by a public URL or path. Safe if missing."""
        if not avatar_url:
            return
        if avatar_url.startswith(("http://", "https://")):
            return
        # Accept either the public URL or a relative path; resolve to local file safely
        clean_url = avatar_url.split("?", 1)[0]
        name = Path(clean_url.rsplit("/", 1)[-1]).name
        if not name:
            return
        target = (self.base_dir / name).resolve()
        if target.parent != self.base_dir:
            return
        if target.exists() and target.is_file():
            try:
                target.unlink()
            except OSError:
                pass

    def path_for(self, user_id: int, ext: str) -> Path:
        return self.base_dir / f"{user_id}.{ext}"

    @staticmethod
    def extension_from_url(avatar_url: str | None) -> str:
        if not avatar_url:
            return ""
        clean_url = avatar_url.split("?", 1)[0]
        return clean_url.rsplit(".", 1)[-1].lower() if "." in clean_url else ""


_singleton: AvatarService | None = None
_singleton_dir: Path | None = None


def get_avatar_service() -> AvatarService:
    """Lazy singleton — mirrors the get_settings / get_session pattern."""
    from integrity_checker.config import get_settings

    global _singleton, _singleton_dir
    env_dir = os.environ.get("AVATARS_DIR")
    base = (
        Path(env_dir)
        if env_dir
        else (
            Path(tempfile.gettempdir()) / "integrity_checker_test_avatars"
            if is_test_runtime()
            else (Path(get_settings().paths.data_dir) / "avatars")
        )
    ).resolve()
    if _singleton is None or _singleton_dir != base:
        _singleton = AvatarService(base_dir=base)
        _singleton_dir = base
    return _singleton
