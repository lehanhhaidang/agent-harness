"""The built-in reader on Vietnamese, English, Chinese, and Japanese files in every supported format."""

import io
import unicodedata
from pathlib import Path

import docx
import pytest
from docx.text.paragraph import Paragraph
from openpyxl import Workbook

from adapters.readers.builtin import SUPPORTED, BuiltinReader
from services.files import checks
from services.ingestion.contracts import ReadError, ReadFailure

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "documents"
VI = "Nhân viên được nghỉ phép 12 ngày mỗi năm. Ngày phép chưa dùng được chuyển sang năm sau, tối đa 5 ngày."
ZH = "员工每年享有十二天带薪年假。未使用的年假可以结转到下一年，最多五天。病假超过两天需要医生证明。"
JA = "社員は毎年十二日の有給休暇を取得できます。未使用の休暇は翌年に繰り越せます。最大五日までです。"

reader = BuiltinReader()


_TONE_MARKS = frozenset("̣̀́̃̉")


def cp1258(text: str) -> bytes:
    """Encode as Windows-1258 files store Vietnamese.

    Letters with breve, circumflex, horn, or stroke are precomposed; the tone mark is a separate character.
    """
    out = bytearray()
    for char in text:
        decomposed = unicodedata.normalize("NFD", char)
        base = unicodedata.normalize("NFC", "".join(c for c in decomposed if c not in _TONE_MARKS))
        tones = "".join(c for c in decomposed if c in _TONE_MARKS)
        out += (base + tones).encode("cp1258")
    return bytes(out)


def text_of(extension: str, data: bytes) -> str:
    return "\n\n".join(s.text for s in reader.read(extension, data).sections)


def test_supports_the_seven_built_in_types() -> None:
    assert frozenset({"txt", "md", "pdf", "docx", "html", "csv", "xlsx"}) == SUPPORTED


# ---------- text encodings ----------


@pytest.mark.parametrize(
    ("text", "encoding"),
    [
        (VI, "utf-8"),
        (VI, "utf-8-sig"),
        (VI, "utf-16"),
        (ZH * 3, "gb18030"),
        (JA * 3, "shift_jis"),
        (ZH + JA, "utf-8"),
    ],
)
def test_text_files_decode_in_common_encodings(text: str, encoding: str) -> None:
    assert text_of("txt", text.encode(encoding)) == text


def test_vietnamese_windows_1258_decodes_to_the_same_letters() -> None:
    assert unicodedata.normalize("NFC", text_of("txt", cp1258(VI * 3))) == VI * 3


def test_markdown_keeps_its_headings() -> None:
    assert text_of("md", "# Nghỉ phép\n\n## Ốm đau\n\nCần giấy bác sĩ.".encode()).startswith("# Nghỉ phép")


# ---------- PDF ----------


def test_pdf_text_per_page_with_page_numbers() -> None:
    document = reader.read("pdf", (FIXTURES / "four_languages.pdf").read_bytes())

    assert [s.page for s in document.sections] == [1, 2, 3, 4]
    texts = [s.text.strip() for s in document.sections]
    assert texts[0] == "Nhân viên được nghỉ phép 12 ngày mỗi năm. Hà Nội, Việt Nam."
    assert texts[1] == "Employees get twelve days of paid leave per year."
    assert texts[2] == "員工每年享有十二天帶薪年假。"
    assert texts[3] == "社員は毎年十二日の有給休暇を取得できます。"


def test_a_pdf_without_a_text_layer_is_a_scan() -> None:
    with pytest.raises(ReadError) as raised:
        reader.read("pdf", (FIXTURES / "scan_no_text.pdf").read_bytes())
    assert raised.value.failure is ReadFailure.NO_TEXT_LAYER


def test_a_damaged_pdf_is_unreadable() -> None:
    with pytest.raises(ReadError) as raised:
        reader.read("pdf", b"%PDF-1.7\nthis is not really a pdf")
    assert raised.value.failure is ReadFailure.UNREADABLE


# ---------- DOCX ----------


def test_docx_headings_lists_and_tables_become_markdown() -> None:
    document = docx.Document()
    document.add_heading("Chính sách nghỉ phép", level=1)
    document.add_paragraph(VI)
    document.add_heading("休暇の種類", level=2)
    document.add_paragraph("年次有給休暇", style="List Bullet")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Loại", "Số ngày"
    table.cell(1, 0).text, table.cell(1, 1).text = "Phép năm", "12"
    buffer = io.BytesIO()
    document.save(buffer)

    text = text_of("docx", buffer.getvalue())

    assert text.split("\n\n")[:4] == ["# Chính sách nghỉ phép", VI, "## 休暇の種類", "- 年次有給休暇"]
    assert "| Loại | Số ngày |\n| --- | --- |\n| Phép năm | 12 |" in text


def test_a_damaged_docx_is_unreadable() -> None:
    with pytest.raises(ReadError) as raised:
        reader.read("docx", b"PK\x03\x04 broken")
    assert raised.value.failure is ReadFailure.UNREADABLE


# ---------- HTML ----------


def test_html_keeps_structure_and_drops_scripts() -> None:
    page = f"""<html><head><title>x</title><style>p {{color: red}}</style></head><body>
    <nav>Menu</nav><h1>Chính sách</h1><p>{VI}</p><script>alert(1)</script>
    <h2>English</h2><ul><li>Paid leave</li><li>Sick   leave</li></ul>
    <table><tr><th>種類</th><th>日数</th></tr><tr><td>有給</td><td>12</td></tr></table>
    <div>{ZH}</div></body></html>"""

    text = text_of("html", page.encode())

    assert text.split("\n\n")[:5] == ["# Chính sách", VI, "## English", "- Paid leave", "- Sick leave"]
    assert "| 種類 | 日数 |\n| --- | --- |\n| 有給 | 12 |" in text
    assert ZH in text
    assert "alert" not in text
    assert "Menu" not in text
    assert "color" not in text


# ---------- CSV and XLSX ----------


def test_csv_rows_become_column_value_sections() -> None:
    data = "Họ tên,Phòng ban,Ghi chú\nNguyễn Văn A,Kỹ thuật,\n山田太郎,営業部,東京\n".encode()

    sections = reader.read("csv", data).sections

    assert [s.text for s in sections] == [
        "Họ tên: Nguyễn Văn A; Phòng ban: Kỹ thuật",
        "Họ tên: 山田太郎; Phòng ban: 営業部; Ghi chú: 東京",
    ]


def test_semicolon_csv_is_sniffed() -> None:
    data = b"Name;Days\nAnnual;12\nSick;5\n"
    assert [s.text for s in reader.read("csv", data).sections] == ["Name: Annual; Days: 12", "Name: Sick; Days: 5"]


def test_xlsx_rows_from_every_sheet() -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["Loại phép", "Số ngày"])
    sheet.append(["Phép năm", 12])
    sheet.append([None, None])
    second = workbook.create_sheet("中文")
    second.append(["类型", "天数"])
    second.append(["年假", 12.0])
    buffer = io.BytesIO()
    workbook.save(buffer)

    sections = reader.read("xlsx", buffer.getvalue()).sections

    assert [s.text for s in sections] == ["Loại phép: Phép năm; Số ngày: 12", "类型: 年假; 天数: 12"]


# ---------- refusals ----------


def test_unsupported_and_empty_files() -> None:
    with pytest.raises(ReadError) as unsupported:
        reader.read("pptx", b"data")
    assert unsupported.value.failure is ReadFailure.UNSUPPORTED
    with pytest.raises(ReadError) as empty:
        reader.read("txt", b"   \n\n  ")
    assert empty.value.failure is ReadFailure.NO_TEXT


@pytest.mark.parametrize("extension", ["docx", "xlsx"])
def test_a_stored_file_that_unpacks_to_too_much_is_not_read(extension: str, monkeypatch: pytest.MonkeyPatch) -> None:
    buffer = io.BytesIO()
    if extension == "docx":
        document = docx.Document()
        document.add_paragraph(VI)
        document.save(buffer)
    else:
        workbook = Workbook()
        workbook.create_sheet().append(["a", "b"])
        workbook.save(buffer)
    monkeypatch.setattr(checks, "MAX_TEXT_BYTES", {"docx": 100, "xlsx": 100})

    with pytest.raises(ReadError) as raised:
        reader.read(extension, buffer.getvalue())

    assert raised.value.failure is ReadFailure.TOO_LARGE


def test_every_paragraph_keeps_its_own_style_and_an_unknown_one_reads_as_text() -> None:
    document = docx.Document()
    for style in ("Heading 1", "Normal", "Heading 2", "List Bullet", "Heading 1", "Title"):
        document.add_paragraph(style, style=style)
    unknown = document.add_paragraph("unknown")
    unknown._p.get_or_add_pPr().get_or_add_pStyle().val = "NoSuchStyle"
    buffer = io.BytesIO()
    document.save(buffer)

    assert text_of("docx", buffer.getvalue()).split("\n\n") == [
        "# Heading 1",
        "Normal",
        "## Heading 2",
        "- List Bullet",
        "# Heading 1",
        "# Title",
        "unknown",
    ]


def test_a_docx_looks_each_style_up_once(monkeypatch: pytest.MonkeyPatch) -> None:
    document = docx.Document()
    for number in range(50):
        document.add_paragraph(str(number))
    buffer = io.BytesIO()
    document.save(buffer)
    looked_up = []
    find = Paragraph.style.__get__

    def style(self: Paragraph) -> object:
        looked_up.append(1)
        return find(self)

    monkeypatch.setattr(Paragraph, "style", property(style))
    text_of("docx", buffer.getvalue())

    assert len(looked_up) == 1
