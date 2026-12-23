# Retrieval fixtures

Invented work documents in Vietnamese and English, and questions with the section that answers each.
The text sources are readable here; the test builds the real files from them (`tests/integration/retrieval/test_work_documents.py`).

- `leave_policy.txt`: becomes a DOCX; `# ` and `## ` lines become "Heading 1" and "Heading 2".
- `contract.txt`: becomes a PDF, one page per `---` separated part. The first page is a table of contents.
- `manual.md`, `price_list.html`: used as they are.
- `questions.json`: the question, the document, and the last part of the expected heading path.
