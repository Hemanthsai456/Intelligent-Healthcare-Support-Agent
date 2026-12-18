"""Private file storage behind a small interface (ADR-09).

Keys are generated here (`uploads/{uuid}`, or `quarantine/{uuid}` for files a malware scan flagged, IHSA 2.0
Phase 6) and validated on every access, so no user input ever
becomes part of a path. Files live outside any publicly served directory and are never returned by
URL: the API exposes metadata and extracted fields only (doc 07 §5.5).

IHSA 2.0 Phase 10: an S3-compatible backend (MinIO, S3) behind the same interface. The bucket must be private;
the API never hands out presigned bucket URLs. A person downloads their own file through a short-lived signed
link to the API (app.documents.links), which re-checks access and writes an audit row on every use."""

from __future__ import annotations

import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from app.core.config import get_settings

logger = logging.getLogger(__name__)
_KEY = re.compile(r"^(?:uploads|quarantine)/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class StorageError(Exception):
    """Storage failure; the message is internal (never shown to users)."""


class FileStorage(Protocol):
    def new_key(self, quarantine: bool = False) -> str: ...
    def save(self, key: str, data: bytes) -> None: ...
    def read(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalFileStorage:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def new_key(self, quarantine: bool = False) -> str:
        return f"{'quarantine' if quarantine else 'uploads'}/{uuid4()}"

    def _path(self, key: str) -> Path:
        if not _KEY.fullmatch(key):
            raise StorageError("invalid storage key")
        path = (self.root / key).resolve()
        if self.root not in path.parents:  # defense in depth; the regex already forbids traversal
            raise StorageError("storage key escapes the storage root")
        return path

    def save(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".partial")
        try:
            # O_EXCL: never overwrite an existing file (keys are random UUIDs, so a clash is a bug).
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp, path)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            raise StorageError(type(exc).__name__) from None

    def read(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except OSError as exc:
            raise StorageError(type(exc).__name__) from None

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(type(exc).__name__) from None


class S3FileStorage:
    """Objects in one private bucket, under the same validated keys. Credentials come from settings (env),
    never from code. Server-side encryption is requested when configured."""

    def __init__(self, bucket: str, *, endpoint_url: str | None = None, region: str | None = None,
                 access_key_id: str | None = None, secret_access_key: str | None = None,
                 server_side_encryption: str | None = None, client=None) -> None:
        if client is None:
            import boto3  # optional dependency: only needed for the S3 backend
            from botocore.config import Config

            client = boto3.client(
                "s3", endpoint_url=endpoint_url, region_name=region, aws_access_key_id=access_key_id,
                aws_secret_access_key=secret_access_key,
                config=Config(signature_version="s3v4", retries={"max_attempts": 3, "mode": "standard"},
                              connect_timeout=5, read_timeout=30),
            )
        self.client = client
        self.bucket = bucket
        self.sse = server_side_encryption

    def new_key(self, quarantine: bool = False) -> str:
        return f"{'quarantine' if quarantine else 'uploads'}/{uuid4()}"

    @staticmethod
    def _check(key: str) -> str:
        if not _KEY.fullmatch(key):
            raise StorageError("invalid storage key")
        return key

    def _error(self, exc: Exception) -> StorageError:
        code = getattr(exc, "response", {}).get("Error", {}).get("Code") if hasattr(exc, "response") else None
        return StorageError(code or type(exc).__name__)

    def save(self, key: str, data: bytes) -> None:
        extra = {"ServerSideEncryption": self.sse} if self.sse else {}
        try:
            # IfNoneMatch: never overwrite an existing object (keys are random UUIDs, so a clash is a bug).
            self.client.put_object(Bucket=self.bucket, Key=self._check(key), Body=data, IfNoneMatch="*", **extra)
        except Exception as exc:  # botocore raises ClientError / EndpointConnectionError and friends
            raise self._error(exc) from None

    def read(self, key: str) -> bytes:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=self._check(key))["Body"].read()
        except StorageError:
            raise
        except Exception as exc:
            raise self._error(exc) from None

    def delete(self, key: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=self._check(key))
        except StorageError:
            raise
        except Exception as exc:
            raise self._error(exc) from None

    def public_access_findings(self) -> list[str]:
        """Best-effort check that the bucket isn't public (for the readiness check). Providers that don't
        support a call are skipped, so an empty list is not a guarantee."""
        findings: list[str] = []
        try:
            status = self.client.get_bucket_policy_status(Bucket=self.bucket)
            if status.get("PolicyStatus", {}).get("IsPublic"):
                findings.append("bucket policy makes the bucket public")
        except Exception as exc:  # noqa: BLE001 - NoSuchBucketPolicy / NotImplemented: nothing public via policy
            logger.debug("bucket_policy_status_unavailable", extra={"error": type(exc).__name__})
        try:
            acl = self.client.get_bucket_acl(Bucket=self.bucket)
            for grant in acl.get("Grants", []):
                if grant.get("Grantee", {}).get("URI", "").endswith(("/global/AllUsers", "/global/AuthenticatedUsers")):
                    findings.append("bucket ACL grants access to everyone")
        except Exception as exc:  # noqa: BLE001
            logger.debug("bucket_acl_unavailable", extra={"error": type(exc).__name__})
        return findings


@lru_cache
def get_storage() -> FileStorage:
    settings = get_settings()
    if settings.document_storage_backend == "s3":
        return S3FileStorage(
            settings.s3_bucket or "",
            endpoint_url=settings.s3_endpoint_url,
            region=settings.s3_region,
            access_key_id=settings.s3_access_key_id.get_secret_value() if settings.s3_access_key_id else None,
            secret_access_key=settings.s3_secret_access_key.get_secret_value()
            if settings.s3_secret_access_key else None,
            server_side_encryption=settings.s3_server_side_encryption,
        )
    return LocalFileStorage(settings.document_storage_dir)
