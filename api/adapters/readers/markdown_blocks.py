"""Small Markdown helpers shared by the DOCX and HTML readers: headings, list items, tables."""

from collections.abc import Sequence

MAX_HEADING_LEVEL = 6


def heading(level: int, text: str) -> str:
    return "#" * max(1, min(level, MAX_HEADING_LEVEL)) + " " + text.strip()


def list_item(text: str) -> str:
    return "- " + text.strip()


def table(rows: Sequence[Sequence[str]]) -> str:
    """A Markdown table; the first row is the header. Empty rows are dropped; cells are flattened to one line."""
    cleaned = [[_cell(c) for c in row] for row in rows if any(c.strip() for c in row)]
    if not cleaned:
        return ""
    width = max(len(r) for r in cleaned)
    padded = [r + [""] * (width - len(r)) for r in cleaned]
    lines = ["| " + " | ".join(padded[0]) + " |", "| " + " | ".join(["---"] * width) + " |"]
    lines.extend("| " + " | ".join(r) + " |" for r in padded[1:])
    return "\n".join(lines)


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")
