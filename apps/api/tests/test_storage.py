"""The encrypted, content-addressed source-file store and `spendlens key init`."""

import hashlib
import stat
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from spendlens_api.cli import main
from spendlens_api.ingest.storage import FileStore, StorageError, init_key

_DATA = b"date,description,amount\n2026-01-05,EXAMPLE STORE,-12.50\n"


@pytest.fixture
def key_file(tmp_path: Path) -> Path:
    path = tmp_path / "secrets" / "key"
    init_key(path)
    return path


@pytest.fixture
def store(tmp_path: Path, key_file: Path) -> FileStore:
    return FileStore(tmp_path / "files", key_file)


def test_init_key_writes_private_key_file(tmp_path: Path) -> None:
    path = tmp_path / "a" / "b" / "key"

    init_key(path)

    Fernet(path.read_bytes())
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_init_key_refuses_to_overwrite(key_file: Path) -> None:
    before = key_file.read_bytes()

    with pytest.raises(FileExistsError):
        init_key(key_file)

    assert key_file.read_bytes() == before


def test_put_returns_sha256_of_plaintext(store: FileStore) -> None:
    stored = store.put(_DATA)

    assert stored.sha256 == hashlib.sha256(_DATA).hexdigest()
    assert stored.size_bytes == len(_DATA)
    assert stored.path.parts[-2:] == (stored.sha256[:2], stored.sha256)


def test_put_stores_ciphertext_not_plaintext(store: FileStore) -> None:
    blob = store.put(_DATA).path.read_bytes()

    assert _DATA not in blob
    assert blob != _DATA


def test_put_same_bytes_is_idempotent(store: FileStore) -> None:
    first = store.put(_DATA)
    modified = first.path.stat().st_mtime_ns

    assert store.put(_DATA) == first
    assert first.path.stat().st_mtime_ns == modified


def test_get_round_trips_bytes(store: FileStore) -> None:
    assert store.get(store.put(_DATA).sha256) == _DATA


def test_exists_and_delete(store: FileStore) -> None:
    sha256 = store.put(_DATA).sha256
    assert store.exists(sha256)

    store.delete(sha256)

    assert not store.exists(sha256)
    with pytest.raises(StorageError):
        store.get(sha256)
    with pytest.raises(StorageError):
        store.delete(sha256)


def test_get_with_wrong_key_raises_storage_error(
    tmp_path: Path, store: FileStore
) -> None:
    sha256 = store.put(_DATA).sha256
    other = tmp_path / "other-key"
    init_key(other)

    with pytest.raises(StorageError):
        FileStore(tmp_path / "files", other).get(sha256)


def test_get_detects_tampered_blob(store: FileStore) -> None:
    stored = store.put(_DATA)
    blob = bytearray(stored.path.read_bytes())
    blob[len(blob) // 2] ^= 1
    stored.path.write_bytes(bytes(blob))

    with pytest.raises(StorageError):
        store.get(stored.sha256)


def test_get_detects_another_files_blob(store: FileStore) -> None:
    first, second = store.put(_DATA), store.put(b"other")
    first.path.write_bytes(second.path.read_bytes())

    with pytest.raises(StorageError):
        store.get(first.sha256)


def test_store_missing_key_file_raises(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        FileStore(tmp_path / "files", tmp_path / "absent")


def test_store_invalid_key_file_raises(tmp_path: Path) -> None:
    path = tmp_path / "key"
    path.write_text("not-a-key")

    with pytest.raises(StorageError) as caught:
        FileStore(tmp_path / "files", path)

    assert "not-a-key" not in str(caught.value)


def test_key_never_appears_in_logs_or_repr(
    store: FileStore, key_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    key = key_file.read_text()
    stored = store.put(_DATA)
    store.get(stored.sha256)
    stored.path.write_bytes(b"broken")
    messages: list[str] = []
    for action in (store.get, store.delete, store.delete):
        try:
            action(stored.sha256)
        except StorageError as error:
            messages += [str(error), error.message]

    assert messages
    assert key not in caplog.text
    assert key not in repr(store)
    assert repr(store) == f"FileStore({str(key_file.parents[1] / 'files')!r})"
    for message in messages:
        assert key not in message


def test_cli_key_init_creates_file_and_refuses_second_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "key"
    monkeypatch.setenv("SPENDLENS_KEY_FILE", str(path))

    assert main(["key", "init"]) == 0
    key = path.read_bytes()

    assert main(["key", "init"]) != 0
    assert "key file exists" in capsys.readouterr().err
    assert path.read_bytes() == key
