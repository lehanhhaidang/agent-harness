"""Identifier generation.

Primary keys are UUID version 7: time-ordered, so new rows land at the end of
B-tree indexes, and generated in the application so every database behaves the same.
"""

from uuid import UUID

from uuid_utils.compat import uuid7


def new_id() -> UUID:
    """Return a new time-ordered UUID (version 7)."""
    return uuid7()
