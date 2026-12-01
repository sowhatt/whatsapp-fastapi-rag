"""Stockage S3-compatible des photos de boutique (bucket Railway).

Inactif tant que les variables MEDIA_S3_* ne sont pas toutes renseignées : get_storage() renvoie alors None.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


class StorageError(RuntimeError):
    pass


@dataclass(frozen=True)
class S3Storage:
    endpoint: str
    bucket: str
    access_key: str
    secret_key: str
    region: str

    def _client(self):
        import boto3
        from botocore.config import Config

        return boto3.client(
            "s3", endpoint_url=self.endpoint, region_name=self.region,
            aws_access_key_id=self.access_key, aws_secret_access_key=self.secret_key,
            config=Config(s3={"addressing_style": "virtual"}, retries={"max_attempts": 2}, connect_timeout=5, read_timeout=15),
        )

    def put(self, key: str, data: bytes, content_type: str) -> None:
        try:
            self._client().put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)
        except Exception as exc:  # noqa: BLE001 - boto lève des erreurs variées
            raise StorageError("Envoi de la photo impossible.") from exc

    def get(self, key: str) -> tuple[bytes, str] | None:
        try:
            obj = self._client().get_object(Bucket=self.bucket, Key=key)
            return obj["Body"].read(), obj.get("ContentType") or "application/octet-stream"
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            if code in {"NoSuchKey", "404", "NotFound"}:
                return None
            raise StorageError("Lecture de la photo impossible.") from exc

    def delete(self, key: str) -> None:
        try:
            self._client().delete_object(Bucket=self.bucket, Key=key)
        except Exception:  # noqa: BLE001 - un objet orphelin n'est pas bloquant
            pass


def get_storage() -> S3Storage | None:
    values = {name: (os.getenv(f"MEDIA_S3_{name.upper()}") or "").strip()
              for name in ("endpoint", "bucket", "access_key_id", "secret_access_key", "region")}
    if not all(values.values()):
        return None
    endpoint = values["endpoint"] if "://" in values["endpoint"] else f"https://{values['endpoint']}"
    return S3Storage(endpoint, values["bucket"], values["access_key_id"], values["secret_access_key"], values["region"])
