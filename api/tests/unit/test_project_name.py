"""The project's old name does not come back to what people read (spec P6-16)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
OLD_NAMES = ("agent harness", "harnesschat", "harness_sk_", "x-harness-")


@pytest.mark.parametrize("place", ["README.md", "guide", "docs", "api/assets", "api/openapi.json"])
def test_people_do_not_read_the_old_name(place: str) -> None:
    path = ROOT / place
    files = [path] if path.is_file() else [f for f in path.rglob("*") if f.suffix in {".md", ".json"}]

    assert files
    for file in files:
        text = file.read_text(encoding="utf-8").lower()
        assert [name for name in OLD_NAMES if name in text] == [], file
