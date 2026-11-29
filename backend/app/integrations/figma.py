"""Minimal Figma REST client (personal access token): who am I, file structure, frame renders."""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.core.config import get_settings
from app.core.errors import AppError

FRAME_TYPES = {"FRAME", "COMPONENT", "COMPONENT_SET", "SECTION"}
_KEY = re.compile(r"figma\.com/(?:design|file|proto)/([A-Za-z0-9]{10,64})")


def parse_file_key(url: str) -> str:
    match = _KEY.search(url)
    if not match:
        raise AppError(422, "invalid_figma_url", "Paste a Figma file link like https://www.figma.com/design/<key>/...")
    return match.group(1)


def _get(token: str, path: str, params: dict[str, str] | None = None, timeout: float = 60) -> Any:
    url = get_settings().figma_api_url + path + ("?" + urllib.parse.urlencode(params) if params else "")
    request = urllib.request.Request(url, headers={"X-Figma-Token": token})  # noqa: S310 (fixed https host)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise AppError(400, "figma_unauthorized", "Figma rejected the token, or it cannot open this file.") from exc
        if exc.code == 404:
            raise AppError(404, "figma_not_found", "Figma could not find that file.") from exc
        if exc.code == 429:
            raise AppError(429, "figma_rate_limited", "Figma's rate limit was reached. Try again in a minute.") from exc
        raise AppError(502, "figma_error", f"Figma returned an error ({exc.code}).") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise AppError(502, "figma_unreachable", "Could not reach Figma.") from exc


def me(token: str) -> str:
    """The token owner's handle; doubles as a token check."""
    return str(_get(token, "/v1/me").get("handle") or "Figma user")


def file_frames(token: str, file_key: str) -> tuple[str, str | None, list[dict[str, str]]]:
    """(file name, last modified, top-level frames as [{node_id, name, page}])."""
    data = _get(token, f"/v1/files/{file_key}", {"depth": "2"})
    frames = [
        {"node_id": node["id"], "name": node.get("name", ""), "page": page.get("name", "")}
        for page in data.get("document", {}).get("children", [])
        for node in page.get("children", [])
        if node.get("type") in FRAME_TYPES
    ]
    return data.get("name", file_key), data.get("lastModified"), frames


def text_layers(token: str, file_key: str, node_ids: list[str]) -> dict[str, list[str]]:
    """Text content per frame, so the analysis can use real labels instead of reading pixels only."""
    data = _get(token, f"/v1/files/{file_key}/nodes", {"ids": ",".join(node_ids)})
    out: dict[str, list[str]] = {}
    for node_id, entry in (data.get("nodes") or {}).items():
        texts: list[str] = []
        stack = [entry.get("document") or {}]
        while stack and len(texts) < 300:
            node = stack.pop()
            if node.get("type") == "TEXT" and node.get("characters"):
                texts.append(node["characters"].strip()[:200])
            stack.extend(node.get("children", []))
        out[node_id] = texts
    return out


def render_png(token: str, file_key: str, node_ids: list[str]) -> dict[str, bytes]:
    """PNG bytes per frame (scale 1). Frames Figma cannot render are left out."""
    urls = _get(token, f"/v1/images/{file_key}", {"ids": ",".join(node_ids), "format": "png", "scale": "1"})
    images: dict[str, bytes] = {}
    for node_id, image_url in (urls.get("images") or {}).items():
        if not image_url or not image_url.startswith("https://"):
            continue
        try:
            with urllib.request.urlopen(image_url, timeout=120) as response:  # noqa: S310 (https only, from Figma)
                images[node_id] = response.read()
        except (urllib.error.URLError, TimeoutError) as exc:
            raise AppError(502, "figma_unreachable", "Could not download a rendered frame from Figma.") from exc
    return images
