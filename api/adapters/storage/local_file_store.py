"""`FileStore` on a local directory (the `harness-storage` volume in Docker).

Invariant: every path this adapter touches is inside `root`. Keys are checked before use:
absolute keys, `..` segments, and anything that resolves outside `root` raise `ValueError`.
"""

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from services.files.contracts import FileKey, StoredFileMissingError

CHUNK_BYTES = 64 * 1024


class LocalFileStore:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def save(self, key: FileKey, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".upload-")
        try:
            with os.fdopen(descriptor, "wb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def load(self, key: FileKey) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError as missing:
            raise StoredFileMissingError from missing

    def load_stream(self, key: FileKey) -> Iterator[bytes]:
        try:
            file = self._path(key).open("rb")
        except FileNotFoundError as missing:
            raise StoredFileMissingError from missing
        return _chunks(file)

    def exists(self, key: FileKey) -> bool:
        return self._path(key).is_file()

    def delete(self, key: FileKey) -> None:
        self._path(key).unlink(missing_ok=True)

    def _path(self, key: FileKey) -> Path:
        relative = PurePosixPath(key)
        if not key or relative.is_absolute() or ".." in relative.parts or "\\" in key or ":" in key:
            raise ValueError(f"storage key escapes the store root: {key!r}")
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"storage key escapes the store root: {key!r}")
        return path


def _chunks(file: BinaryIO) -> Iterator[bytes]:
    with file:
        while chunk := file.read(CHUNK_BYTES):
            yield chunk
