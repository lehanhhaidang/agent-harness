# Document fixtures

- `four_languages.pdf`: four pages, one sentence each in Vietnamese, English, Chinese (traditional characters), and Japanese, with embedded font subsets (Arial, MS Gothic). Generated once with `fpdf2`; it is not a project dependency.
- `scan_no_text.pdf`: one page with a filled rectangle and no text, standing in for a scanned PDF.

Other formats (TXT in several encodings, DOCX, HTML, CSV, XLSX) are built inside the tests.
