"""HTTP client for the companion plugin and the WordPress media library."""

from __future__ import annotations

import mimetypes
import re
import time
from pathlib import Path
from typing import Any

import httpx

from .elementor import EditError

IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
MAGIC = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"GIF8", "image/gif"))
MAX_IMAGE_BYTES = 12 * 1024 * 1024


def sniff_image(data: bytes) -> str | None:
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((kind for magic, kind in MAGIC if data.startswith(magic)), None)


class WordPress:
    def __init__(self, url: str, user: str, app_password: str, media_dir: Path | None = None,
                 timeout: float = 60, transport: httpx.BaseTransport | None = None):
        local = re.match(r"^http://(localhost|127\.0\.0\.1|\[::1\]|[\w-]+\.(test|local|localhost))(:\d+)?(/|$)", url)
        if not url.startswith("https://") and not local:
            raise ValueError("WP_URL must use https:// (application passwords are sent with every request)")
        self.url = url.rstrip("/")
        self.media_dir = media_dir.resolve() if media_dir else None
        self.http = httpx.Client(auth=(user, app_password), timeout=timeout, transport=transport,
                                 headers={"User-Agent": "wordpress-mcp-editor/1.0"})

    def call(self, method: str, path: str, **kwargs: Any) -> Any:
        """Reads are retried on network errors and 5xx. Writes never are: a lost reply may still have saved."""
        attempts = 3 if method == "GET" else 1
        for attempt in range(attempts):
            try:
                res = self.http.request(method, f"{self.url}/wp-json{path}", **kwargs)
            except httpx.TransportError as exc:
                if attempt == attempts - 1:
                    raise EditError(f"WordPress is unreachable: {exc}") from exc
            else:
                if res.status_code < 500 or attempt == attempts - 1:
                    break
            time.sleep(0.5 * 2 ** attempt)
        try:
            data = res.json()
        except ValueError:
            raise EditError(f"WordPress answered {res.status_code} with something that isn't JSON. "
                            "Is the MCP Site Editor plugin active and are permalinks enabled?") from None
        if res.status_code >= 400:
            raise EditError(f"WordPress {res.status_code}: {data.get('message', 'error')}")
        return data

    def api(self, method: str, path: str, **kwargs: Any) -> Any:
        return self.call(method, "/mcp-editor/v1" + path, **kwargs)

    def upload_image(self, source: str, alt: str) -> dict:
        """Upload a file from the media folder. Arbitrary paths and URLs are refused on purpose."""
        if self.media_dir is None:
            raise EditError("Image upload is off. Set WP_MEDIA_DIR to the folder images may come from.")
        path = (self.media_dir / source).resolve()
        if not path.is_relative_to(self.media_dir) or not path.is_file():
            raise EditError(f"'{source}' is not a file inside the media folder. Available: {', '.join(self.local_images()) or 'none'}")
        if path.stat().st_size > MAX_IMAGE_BYTES:
            raise EditError("The image is larger than 12 MB")
        data = path.read_bytes()
        kind = sniff_image(data)
        if kind is None:
            raise EditError("Only JPEG, PNG, WebP and GIF images can be uploaded")
        name = re.sub(r"[^\w.-]+", "-", path.stem) + IMAGE_TYPES[kind]
        media = self.call("POST", "/wp/v2/media", content=data,
                          headers={"Content-Type": kind, "Content-Disposition": f'attachment; filename="{name}"'})
        if alt:
            self.call("POST", f"/wp/v2/media/{media['id']}", json={"alt_text": alt})
        return {"id": media["id"], "url": media["source_url"], "alt": alt}

    def local_images(self) -> list[str]:
        if self.media_dir is None or not self.media_dir.is_dir():
            return []
        return sorted(str(p.relative_to(self.media_dir)) for p in self.media_dir.rglob("*")
                      if (mimetypes.guess_type(p.name)[0] or "") in IMAGE_TYPES)[:100]
