"""Small, local-first client for the public Gemini video REST API."""
from __future__ import annotations

import base64
import binascii
import hashlib
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, urljoin, parse_qsl

import httpx

BASE = "https://generativelanguage.googleapis.com/v1beta"
API_HOST = "generativelanguage.googleapis.com"
MODELS = {
    "veo-3.1-generate-preview",
    "veo-3.1-fast-generate-preview",
    "veo-3.1-lite-generate-preview",
}
DEFAULT_MODEL = "veo-3.1-generate-preview"
MAX_REFERENCE_BYTES = 20 * 1024 * 1024
MAX_VIDEO_BYTES = 256 * 1024 * 1024
MAX_ENCODED = 4 * ((MAX_REFERENCE_BYTES + 2) // 3)
OP = re.compile(r"(?:models/[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*/)?operations/[A-Za-z0-9_-]{1,200}\Z")
DATA_URI = re.compile(r"data:(image/(?:png|jpeg|webp));base64,(.*)\Z", re.DOTALL)


def decode_reference(value: str) -> dict[str, str]:
    """Accept inline image bytes only; never fetch URLs or read local paths."""
    if not isinstance(value, str) or len(value) > MAX_ENCODED + 128:
        raise ValueError("Reference is too large or invalid")
    value = value.strip()
    declared = None
    match = DATA_URI.fullmatch(value)
    if match:
        declared, value = match.groups()
    if len(value) > MAX_ENCODED or ":" in value or not value:
        raise ValueError("Use an inline base64 PNG, JPEG or WebP, not a URL or file path")
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid inline base64 reference") from exc
    if len(raw) > MAX_REFERENCE_BYTES:
        raise ValueError("Reference exceeds 20 MiB")
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif raw.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise ValueError("Unsupported image signature")
    if declared is not None and mime != declared:
        raise ValueError("Declared image type does not match its bytes")
    return {"mimeType": mime, "data": base64.b64encode(raw).decode("ascii")}


def operation_path(value: str) -> str:
    if not isinstance(value, str) or not OP.fullmatch(value):
        raise ValueError("Invalid Veo operation name")
    return value


def download_headers(uri: str, key: str, *, first: bool) -> dict[str, str]:
    """Only the Gemini origin gets the API key; signed redirects never do."""
    try:
        parsed = urlsplit(uri)
        host = parsed.hostname or ""
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid download URI") from exc
    if parsed.scheme != "https" or port not in (None, 443) or parsed.username is not None or parsed.password is not None or parsed.fragment:
        raise ValueError("Invalid download URI")
    if any(k.lower() in {"key", "api_key", "api-key", "x-goog-api-key"} for k, _ in parse_qsl(parsed.query)):
        raise ValueError("Download URI must not contain an API key")
    if host == API_HOST:
        if not re.fullmatch(r"/v1beta/files/[A-Za-z0-9_-]{1,200}:download", parsed.path):
            raise ValueError("Unexpected Gemini download path")
        return {"x-goog-api-key": key} if first else {}
    if not first and (host == "storage.googleapis.com" or host.endswith(".googleusercontent.com")):
        return {}
    raise ValueError("Untrusted video download origin")


def request_payload(prompt: str, references: list[str], aspect_ratio: str,
                    resolution: str, duration_seconds: int, model: str,
                    confirm_cost: bool) -> dict:
    if confirm_cost is not True:
        raise ValueError("Video generation may incur Google charges; set confirm_cost=true only after user authorization")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 20_000:
        raise ValueError("Prompt must be 1–20,000 characters")
    if model not in MODELS or aspect_ratio not in ("16:9", "9:16"):
        raise ValueError("Unsupported model or aspect ratio")
    if resolution not in ("720p", "1080p", "4k") or duration_seconds not in (4, 6, 8):
        raise ValueError("Unsupported resolution or duration")
    if len(references) > 3:
        raise ValueError("At most three reference images")
    if (references or resolution != "720p") and duration_seconds != 8:
        raise ValueError("References and higher resolutions require 8 seconds")
    if model == "veo-3.1-lite-generate-preview" and resolution == "4k":
        raise ValueError("Veo Lite does not support 4k")
    instance = {"prompt": prompt.strip()}
    if references:
        instance["referenceImages"] = [
            {"image": {"inlineData": decode_reference(ref)}, "referenceType": "asset"}
            for ref in references
        ]
    return {"instances": [instance], "parameters": {
        "numberOfVideos": 1, "aspectRatio": aspect_ratio,
        "resolution": resolution, "durationSeconds": duration_seconds,
    }}


def _uri(operation: dict) -> str | None:
    try:
        value = operation["response"]["generateVideoResponse"]["generatedSamples"][0]["video"]["uri"]
        return value if isinstance(value, str) else None
    except (KeyError, IndexError, TypeError):
        return None


class VeoClient:
    def __init__(self, api_key: str, output_dir: Path, http: httpx.AsyncClient):
        if not api_key.strip():
            raise ValueError("Set GEMINI_API_KEY in the environment")
        self.key = api_key.strip()
        self.output_dir = output_dir.resolve()
        self.http = http

    async def _json(self, method: str, url: str, **kwargs) -> dict:
        try:
            response = await self.http.request(method, url, headers={"x-goog-api-key": self.key},
                                               follow_redirects=False, **kwargs)
        except httpx.HTTPError:
            raise RuntimeError("Gemini API connection failed") from None
        if not response.is_success:
            raise RuntimeError(f"Gemini API returned HTTP {response.status_code}")
        try:
            result = response.json()
        except ValueError:
            raise RuntimeError("Gemini API returned invalid JSON") from None
        if not isinstance(result, dict):
            raise RuntimeError("Unexpected Gemini API response")
        return result

    async def generate(self, prompt: str, references: list[str], aspect_ratio: str,
                       resolution: str, duration_seconds: int, model: str,
                       confirm_cost: bool) -> dict:
        payload = request_payload(prompt, references, aspect_ratio, resolution,
                                  duration_seconds, model, confirm_cost)
        response = await self._json("POST", f"{BASE}/models/{model}:predictLongRunning", json=payload)
        op = operation_path(response.get("name", ""))
        return {"operation_name": op, "status": "running", "model": model}

    async def _operation(self, name: str) -> dict:
        return await self._json("GET", f"{BASE}/{operation_path(name)}")

    async def status(self, name: str) -> dict:
        operation = await self._operation(name)
        done = bool(operation.get("done"))
        failed = bool(operation.get("error"))
        return {"operation_name": name, "done": done, "status":
                "failed" if failed else "complete" if done else "running",
                "video_ready": bool(done and not failed and _uri(operation))}

    async def download(self, name: str) -> dict:
        operation = await self._operation(name)
        uri = _uri(operation) if operation.get("done") and not operation.get("error") else None
        if not uri:
            return {"status": "not_ready", "operation_name": name}
        self.output_dir.mkdir(parents=True, exist_ok=True)
        prefix = "veo-" + hashlib.sha256(name.encode()).hexdigest()[:12] + "-"
        first = True
        for _ in range(4):
            headers = download_headers(uri, self.key, first=first)
            try:
                async with self.http.stream("GET", uri, headers=headers, follow_redirects=False) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location")
                        if not location:
                            raise ValueError("Missing download redirect")
                        uri = urljoin(uri, location)
                        first = False
                        continue
                    if not response.is_success:
                        raise RuntimeError(f"Video download returned HTTP {response.status_code}")
                    media = response.headers.get("content-type", "").split(";", 1)[0].lower()
                    if media not in {"video/mp4", "application/octet-stream"}:
                        raise ValueError("Unexpected video content type")
                    count = 0
                    head = bytearray()
                    path: Path | None = None
                    try:
                        with tempfile.NamedTemporaryFile(dir=self.output_dir, prefix=prefix, suffix=".mp4", delete=False) as f:
                            path = Path(f.name)
                            async for chunk in response.aiter_bytes():
                                count += len(chunk)
                                if count > MAX_VIDEO_BYTES:
                                    raise ValueError("Video exceeds 256 MiB")
                                if len(head) < 12:
                                    head += chunk[:12-len(head)]
                                f.write(chunk)
                        if len(head) < 12 or head[4:8] != b"ftyp":
                            raise ValueError("Downloaded file is not an MP4")
                    except BaseException:
                        if path is not None:
                            path.unlink(missing_ok=True)
                        raise
                    return {"status": "complete", "operation_name": name, "path": str(path), "bytes": count}
            except httpx.HTTPError:
                raise RuntimeError("Video download connection failed") from None
        raise ValueError("Too many download redirects")
