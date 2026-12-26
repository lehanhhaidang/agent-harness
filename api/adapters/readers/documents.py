"""PDF, DOCX, and HTML to text sections, keeping headings and tables as Markdown.

PDF: text per page with its page number (pypdfium2, Apache-2.0/BSD; PyMuPDF is avoided for its
AGPL license). A PDF where no page has text is a scan. DOCX: paragraphs and tables in document
order; "Heading N" and "Title" styles become Markdown headings, list styles become list
items. HTML: headings, paragraphs, list items, tables, and preformatted blocks become Markdown;
scripts, styles, and other non-content elements are dropped.
"""

import io
import re
import zipfile
from collections.abc import Callable, Iterator

import docx
import pypdfium2
from bs4 import BeautifulSoup, NavigableString, Tag
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from adapters.readers.markdown_blocks import heading, list_item, table
from domain.ingestion.chunking import Section
from services.ingestion.contracts import ReadError, ReadFailure

# ---------- PDF ----------


def read_pdf(data: bytes) -> list[Section]:
    try:
        pdf = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as error:
        raise ReadError(ReadFailure.UNREADABLE) from error
    try:
        sections = [Section(text=text, page=number) for number, text in enumerate(_pdf_pages(pdf), start=1)]
    finally:
        pdf.close()
    if not sections:
        raise ReadError(ReadFailure.NO_TEXT)
    if not any(s.text.strip() for s in sections):
        raise ReadError(ReadFailure.NO_TEXT_LAYER)
    return [s for s in sections if s.text.strip()]


def _pdf_pages(pdf: pypdfium2.PdfDocument) -> Iterator[str]:
    for page in pdf:
        text_page = page.get_textpage()
        try:
            yield text_page.get_text_range()
        finally:
            text_page.close()
            page.close()


# ---------- DOCX ----------

_HEADING_STYLE = re.compile(r"^heading (\d)$", re.IGNORECASE)


def read_docx(data: bytes) -> list[Section]:
    try:
        document = docx.Document(io.BytesIO(data))
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as error:
        raise ReadError(ReadFailure.UNREADABLE) from error
    styles: dict[str | None, str] = {}
    blocks: list[str] = []
    for element in document.element.body.iterchildren():
        if element.tag == qn("w:p"):
            blocks.append(_docx_paragraph(Paragraph(element, document), styles))
        elif element.tag == qn("w:tbl"):
            rows = Table(element, document).rows
            blocks.append(table([[cell.text for cell in row.cells] for row in rows]))
    return [Section(text="\n\n".join(b for b in blocks if b.strip()))]


def _docx_paragraph(paragraph: Paragraph, styles: dict[str | None, str]) -> str:
    """`styles` keeps the names found so far by style id: python-docx searches every style on each lookup."""
    text = paragraph.text.strip()
    style_id = paragraph._p.style
    if style_id not in styles:
        found = paragraph.style
        styles[style_id] = (found.name if found is not None else "") or ""
    style = styles[style_id]
    if not text:
        return ""
    if style.lower() == "title":
        return heading(1, text)
    level = _HEADING_STYLE.match(style)
    if level:
        return heading(int(level.group(1)), text)
    if style.lower().startswith("list"):
        return list_item(text)
    return text


# ---------- HTML ----------

_DROPPED = ("script", "style", "noscript", "template", "head", "svg", "iframe", "nav", "footer")
_HEADINGS = {f"h{n}": n for n in range(1, 7)}
_BLOCKS = frozenset({"p", "div", "section", "article", "main", "header", "blockquote", "figcaption", "dd", "dt"})


def read_html(text: str) -> list[Section]:
    soup = BeautifulSoup(text, "html.parser")
    for element in soup.find_all(_DROPPED):
        element.decompose()
    root = soup.body or soup
    blocks = [b for b in _html_blocks(root) if b.strip()]
    return [Section(text="\n\n".join(blocks))]


def _html_blocks(node: Tag) -> Iterator[str]:
    inline: list[str] = []
    for child in node.children:
        if isinstance(child, NavigableString):
            inline.append(str(child))
            continue
        if not isinstance(child, Tag):
            continue
        block = _html_block(child)
        if block is None:
            inline.append(child.get_text(" "))
            continue
        if inline:
            yield " ".join("".join(inline).split())
            inline = []
        yield from block
    if inline:
        yield " ".join("".join(inline).split())


def _html_block(tag: Tag) -> Iterator[str] | None:
    """Markdown blocks for a block-level tag, or None for inline content."""
    name = tag.name
    if name in _HEADINGS:
        return iter([heading(_HEADINGS[name], tag.get_text(" "))])
    if name in {"ul", "ol"} or name in _BLOCKS:
        return _html_blocks(tag)
    render = _RENDERERS.get(name)
    return iter([render(tag)]) if render else None


def _html_table(tag: Tag) -> str:
    return table([[c.get_text(" ") for c in tr.find_all(["th", "td"])] for tr in tag.find_all("tr")])


_RENDERERS: dict[str, Callable[[Tag], str]] = {
    "li": lambda tag: list_item(" ".join(tag.get_text(" ").split())),
    "table": _html_table,
    "pre": lambda tag: "```\n" + tag.get_text() + "\n```",
    "br": lambda _tag: "",
}
