"""Compact, portable byte encoding of float vectors: little-endian float32.

Used for cached embeddings in the database and in Redis. Never pickle: unpickling stored
bytes would run code if the store were tampered with.
"""

import struct
from collections.abc import Sequence

FLOAT_BYTES = 4


def pack_vector(vector: Sequence[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *vector)


def unpack_vector(data: bytes) -> tuple[float, ...]:
    """Raises `ValueError` when `data` is not a whole number of float32 values."""
    if len(data) % FLOAT_BYTES:
        raise ValueError("vector bytes are not a multiple of 4")
    return struct.unpack(f"<{len(data) // FLOAT_BYTES}f", data)
