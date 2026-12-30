"""File storage: a local folder, or an S3-compatible server such as MinIO."""

import io
import os
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from minio import Minio
from minio.error import S3Error

from app.core.config import get_settings


class Storage(Protocol):
    def save(self, key: str, data: bytes) -> None: ...
    def load(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Storage key is outside the storage folder")
        return path

    def save(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "xb") as file:  # "x": an original is never overwritten
            file.write(data)
            file.flush()
            os.fsync(file.fileno())

    def load(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class S3Storage:
    def __init__(self, client: Minio, bucket: str):
        self.client, self.bucket = client, bucket
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)

    def _exists(self, key: str) -> bool:
        try:
            self.client.stat_object(self.bucket, key)
        except S3Error as exc:
            if exc.code in {"NoSuchKey", "NoSuchObject", "NotFound"}:
                return False
            raise
        return True

    def save(self, key: str, data: bytes) -> None:
        if self._exists(key):
            raise FileExistsError(key)  # an original is never overwritten
        self.client.put_object(self.bucket, key, io.BytesIO(data), len(data), content_type="application/pdf")

    def load(self, key: str) -> bytes:
        response = self.client.get_object(self.bucket, key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def delete(self, key: str) -> None:
        self.client.remove_object(self.bucket, key)


@lru_cache
def _s3() -> S3Storage:
    c = get_settings()
    client = Minio(c.s3_endpoint, access_key=c.s3_access_key, secret_key=c.s3_secret_key, secure=c.s3_secure)
    return S3Storage(client, c.s3_bucket)


def get_storage() -> Storage:
    settings = get_settings()
    return _s3() if settings.storage == "s3" else LocalStorage(settings.storage_dir)
