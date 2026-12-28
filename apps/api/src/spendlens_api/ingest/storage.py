"""The encrypted, content-addressed store of imported source files."""

from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from rn_forge.commons.exceptions import AppException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.db.models import AuditEvent, SourceFile

__all__ = ["FileStore", "StorageError", "StoredFile", "delete_source_file", "init_key"]


class StorageError(AppException):
    """A key or a stored file is missing or unusable."""


@dataclass(frozen=True)
class StoredFile:
    """A stored file: the hash and size of its plaintext, and where it is."""

    sha256: str
    path: Path
    size_bytes: int


def init_key(path: Path) -> None:
    """Write a new key to `path`, readable by its owner only.

    Raises `FileExistsError` if `path` exists.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        os.fchmod(file.fileno(), 0o600)
        file.write(Fernet.generate_key())


class FileStore:
    """Files encrypted under one key and named by the SHA-256 of their contents."""

    def __init__(self, storage_dir: Path, key_file: Path) -> None:
        """Read the key from `key_file`.

        Raises:
            StorageError: the key file is missing or holds no valid key.
        """
        self._storage_dir = storage_dir
        try:
            self._fernet = Fernet(key_file.read_bytes())
        except OSError:
            raise StorageError("cannot read the key file {}", key_file) from None
        except ValueError:
            raise StorageError("{} does not hold a valid key", key_file) from None

    def __repr__(self) -> str:
        return f"FileStore({str(self._storage_dir)!r})"

    def _path(self, sha256: str) -> Path:
        return self._storage_dir / sha256[:2] / sha256

    def put(self, data: bytes) -> StoredFile:
        """Store `data` encrypted; bytes already stored are not written again."""
        sha256 = hashlib.sha256(data).hexdigest()
        path = self._path(sha256)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            # Written beside the target, so a blob is never seen half written.
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
                file.write(self._fernet.encrypt(data))
            os.replace(file.name, path)
        return StoredFile(sha256, path, len(data))

    def get(self, sha256: str) -> bytes:
        """Return the plaintext of the file with hash `sha256`.

        Raises:
            StorageError: there is no such file, or it does not decrypt to
                contents with that hash.
        """
        try:
            data = self._fernet.decrypt(self._path(sha256).read_bytes())
        except FileNotFoundError:
            raise StorageError("no stored file {}", sha256) from None
        except InvalidToken:
            raise StorageError("cannot decrypt stored file {}", sha256) from None
        if hashlib.sha256(data).hexdigest() != sha256:
            raise StorageError("stored file {} holds other contents", sha256)
        return data

    def exists(self, sha256: str) -> bool:
        """Whether a file with hash `sha256` is stored."""
        return self._path(sha256).is_file()

    def delete(self, sha256: str) -> None:
        """Remove the file with hash `sha256`.

        Raises:
            StorageError: there is no such file.
        """
        try:
            self._path(sha256).unlink()
        except FileNotFoundError:
            raise StorageError("no stored file {}", sha256) from None


async def delete_source_file(
    session: AsyncSession, store: FileStore, household_id: int, sha256: str
) -> None:
    """Delete a household's stored file for its user and record who did.

    The file's record and the ledger rows that came from it stay.

    Raises:
        StorageError: the household has no such file, or it is already deleted.
    """
    source = await session.scalar(
        select(SourceFile).where(
            SourceFile.household_id == household_id, SourceFile.sha256 == sha256
        )
    )
    if source is None:
        raise StorageError("source file not found")
    if source.deleted_at is not None:
        raise StorageError("source file already deleted")
    now = datetime.now(UTC)
    before = {"blob_path": source.blob_path, "deleted_at": None}
    source.blob_path = None
    source.deleted_at = now
    session.add(
        AuditEvent(
            household_id=household_id,
            actor="cli",
            entity_type="source_file",
            entity_id=source.id,
            before=before,
            after={"blob_path": None, "deleted_at": now.isoformat()},
            reason="user delete",
            occurred_at=now,
        )
    )
    await session.flush()
    # Last, so that a failure above keeps the file. A blob already gone is what
    # an earlier attempt that failed to commit leaves behind.
    if store.exists(sha256):
        store.delete(sha256)
