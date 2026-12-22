"""Questions about work documents find the section that answers them, by keywords only (spec P1-later-05)."""

import io
import json
from pathlib import Path

import docx
import pytest
from sqlalchemy.orm import Session, sessionmaker

from enums.knowledge import RetrievalMethod
from repositories.knowledge.app_knowledge_repository import SqlAppKnowledgeStore
from repositories.retrieval.search_repository import SqlSearchIndex
from services.ingestion.indexing import IndexOutcome
from services.knowledge.contracts import EmbeddingChoice, GeneralChunking, KnowledgeBaseId, RetrievalSettings
from services.retrieval.contracts import Requester, SearchScope
from services.retrieval.service import RetrievalService
from tests.integration.knowledge_world import World, build_world
from tests.integration.retrieval.test_retrieval import NoExternal

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "rag"
TOP_K = 4


def _docx(source: str) -> bytes:
    document = docx.Document()
    for line in source.splitlines():
        marks, _, title = line.partition(" ")
        if marks in {"#", "##"}:
            document.add_heading(title, level=len(marks))
        else:
            document.add_paragraph(line)
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def _pdf(pages: list[str]) -> bytes:
    """A minimal PDF: one Helvetica text object per page (ASCII only)."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for index, page in enumerate(pages):
        lines = " ".join(f"({line}) Tj T*" for line in page.strip().splitlines())
        stream = f"BT /F1 11 Tf 14 TL 50 780 Td {lines} ET"
        page_object = (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842]"
            f" /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * index} 0 R >>"
        )
        objects += [page_object, f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"]
    body, offsets = "%PDF-1.4\n", []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(body))
        body += f"{number} 0 obj\n{content}\nendobj\n"
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    size = len(objects) + 1
    trailer = f"xref\n0 {size}\n0000000000 65535 f \n{table}trailer\n<< /Size {size} /Root 1 0 R >>\n"
    return f"{body}{trailer}startxref\n{len(body)}\n%%EOF".encode("ascii")


@pytest.fixture
def world(session_factory: sessionmaker[Session], tmp_path: Path) -> World:
    return build_world(session_factory, tmp_path)


@pytest.fixture
def knowledge_base(world: World) -> KnowledgeBaseId:
    kb = world.knowledge_base(chunking=GeneralChunking(max_chars=500, overlap_chars=50), embedding=EmbeddingChoice())
    files = {
        "leave_policy.docx": _docx((FIXTURES / "leave_policy.txt").read_text(encoding="utf-8")),
        "contract.pdf": _pdf((FIXTURES / "contract.txt").read_text(encoding="utf-8").split("---\n")),
        "manual.md": (FIXTURES / "manual.md").read_bytes(),
        "price_list.html": (FIXTURES / "price_list.html").read_bytes(),
    }
    for name, data in files.items():
        assert world.index(kb, world.upload(kb, name, data)) is IndexOutcome.INDEXED
    return kb


def test_each_question_finds_its_section(world: World, knowledge_base: KnowledgeBaseId) -> None:
    retrieval = RetrievalService(
        knowledge_bases=world.knowledge,
        apps=SqlAppKnowledgeStore(world.sessions),
        index=SqlSearchIndex(world.sessions),
        embedder=world.embedder,
        external=NoExternal(),
    )
    settings = RetrievalSettings(method=RetrievalMethod.FULL_TEXT, top_k=TOP_K)
    missed = []
    for case in json.loads((FIXTURES / "questions.json").read_text(encoding="utf-8")):
        result = retrieval.retrieve(world.workspace_id, knowledge_base, Requester(), case["question"], settings)
        found = [(chunk.document_name, chunk.heading.split(" > ")[-1]) for chunk in result.chunks]
        if (case["document"], case["section"]) not in found:
            missed.append((case["question"], found))

    assert missed == []
    assert world.embedder.calls == []


def test_the_contents_page_makes_no_sections_and_tables_repeat_their_header(
    world: World, knowledge_base: KnowledgeBaseId
) -> None:
    documents = world.knowledge.list_documents(world.workspace_id, knowledge_base)
    segments = {d.name: world.segments(d.id) for d in documents}

    contract = [(s.page, s.heading) for s in segments["contract.pdf"]]
    assert contract[0] == (1, "")
    assert [heading for _, heading in contract if heading.startswith("Article")] == [
        "Article 1. Scope of work",
        "Article 2. Price and payment",
        "Article 3. Delivery",
        "Article 4. Warranty",
        "Article 5. Penalties",
        "Article 6. Termination",
        "Article 7. Governing law",
    ]
    priced = [s for s in segments["price_list.html"] if s.heading.endswith(("Bán lẻ", "Bán sỉ"))]
    assert len(priced) > 4
    assert all("| Mã hàng | Tên hàng | Đơn giá | Tồn kho |" in s.content for s in priced)


def test_a_document_indexed_before_headings_is_still_found(world: World, knowledge_base: KnowledgeBaseId) -> None:
    with world.sessions.begin() as session:
        for document in world.knowledge.list_documents(world.workspace_id, knowledge_base):
            for segment in world.segments(document.id):
                session.merge(segment).heading = ""

    hits = SqlSearchIndex(world.sessions).keyword_search(
        SearchScope(world.workspace_id, knowledge_base), ["arbitration"], None, 5
    )

    assert [(h.document_name, h.heading) for h in hits] == [("contract.pdf", "")]
