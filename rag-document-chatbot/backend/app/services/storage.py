"""Supabase Storage client (REST API over httpx).

Only the backend holds the service-role key; the browser gets short-lived
signed URLs to open PDFs.
"""

from __future__ import annotations

import logging
from typing import Protocol
from urllib.parse import quote

import httpx

from app.core.exceptions import ExternalServiceError, NotFound, ServiceNotConfigured

logger = logging.getLogger(__name__)


class StorageBackend(Protocol):
    def upload(self, path: str, data: bytes, content_type: str = "application/pdf") -> None: ...
    def download(self, path: str) -> bytes: ...
    def delete(self, path: str) -> None: ...
    def signed_url(self, path: str, expires_in: int) -> str: ...
    def health(self) -> bool: ...


class SupabaseStorage:
    def __init__(self, supabase_url: str, service_key: str, bucket: str, timeout: float = 60.0) -> None:
        if not supabase_url or not service_key:
            raise ServiceNotConfigured("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set")
        self.base = supabase_url.rstrip("/") + "/storage/v1"
        self.bucket = bucket
        headers = {"apikey": service_key}
        # Legacy service_role keys are JWTs and must also be sent as a Bearer token.
        # New-style secret keys (sb_secret_...) are accepted via the apikey header.
        if service_key.startswith("eyJ"):
            headers["Authorization"] = f"Bearer {service_key}"
        self._client = httpx.Client(headers=headers, timeout=timeout)

    def _obj(self, path: str) -> str:
        return f"{self.base}/object/{self.bucket}/{quote(path)}"

    @staticmethod
    def _raise(resp: httpx.Response, action: str, path: str) -> None:
        if resp.status_code == 404 or (resp.status_code == 400 and "not found" in resp.text.lower()):
            raise NotFound(f"Storage object not found: {path}")
        if resp.status_code >= 400:
            logger.error("Storage %s failed for %s: %s %s", action, path, resp.status_code, resp.text[:300])
            raise ExternalServiceError(f"Storage {action} failed ({resp.status_code})")

    def upload(self, path: str, data: bytes, content_type: str = "application/pdf") -> None:
        try:
            resp = self._client.post(
                self._obj(path), content=data, headers={"Content-Type": content_type, "x-upsert": "false"}
            )
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Storage upload failed: {exc}") from exc
        self._raise(resp, "upload", path)

    def download(self, path: str) -> bytes:
        try:
            resp = self._client.get(self._obj(path))
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Storage download failed: {exc}") from exc
        self._raise(resp, "download", path)
        return resp.content

    def delete(self, path: str) -> None:
        try:
            resp = self._client.request(
                "DELETE", f"{self.base}/object/{self.bucket}", json={"prefixes": [path]}
            )
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Storage delete failed: {exc}") from exc
        if resp.status_code == 404:
            return  # already gone - deletion is idempotent
        self._raise(resp, "delete", path)

    def signed_url(self, path: str, expires_in: int) -> str:
        try:
            resp = self._client.post(
                f"{self.base}/object/sign/{self.bucket}/{quote(path)}", json={"expiresIn": expires_in}
            )
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Storage sign failed: {exc}") from exc
        self._raise(resp, "sign", path)
        signed = resp.json().get("signedURL") or resp.json().get("signedUrl")
        if not signed:
            raise ExternalServiceError("Storage did not return a signed URL")
        return signed if signed.startswith("http") else f"{self.base}{signed}"

    def health(self) -> bool:
        try:
            resp = self._client.get(f"{self.base}/bucket/{self.bucket}")
            return resp.status_code == 200
        except httpx.HTTPError:
            return False
