"""Finding the headings of a document, so chunks follow its sections and carry their names.

Markdown headings (`#` to `######`, outside code fences) are used when there are any: the DOCX,
HTML, Docling, and Unstructured readers write them. Only a text without one, which is most PDF and
plain text files, is searched for lines that start with a section word and a number: part, chapter,
section, and article in Vietnamese, English, Chinese, and Japanese. Bare numbering such as
`1.2 Scope` is not a heading, because it looks the same as a list item.

A line that starts like a heading can also be:
- A sentence ("Điều 5 của Luật này quy định..."): refused.
- An article whose text follows on the same line ("Điều 5. Bên A phải trả..."): the heading is only
  its label, so the text is never filed under the article before it.
- An entry of a table of contents: three or more headings with nothing between them are refused,
  unless each is below the one before (part, chapter, article). The chain that ends such a list
  stays when the list already named it: it is the first real chapter, right after the contents.
- A running page header that repeats the current section: refused.

Input is normalized text (`domain.ingestion.text.normalize_text`).

Invariant: headings are ordered, do not overlap, and never start inside a closed code fence.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

MAX_HEADING_CHARS = 120
MIN_CONTENTS_ENTRIES = 3
MIN_WRAPPING_LINE_CHARS = 40
"""In a table of contents, a line at least this long may have wrapped onto the next one."""
ARTICLE_LEVEL = 4

_MARKDOWN = re.compile(r"^(#{1,6})[ \t]+([^\n]*?)(?:[ \t]+#+)?[ \t]*$", re.MULTILINE)
_FENCE = re.compile(r"^(`{3,}|~{3,})([^\n]*)$", re.MULTILINE)

_WORD_LEVELS = {
    "phần": 1,
    "part": 1,
    "chương": 2,
    "chapter": 2,
    "mục": 3,
    "section": 3,
    "điều": ARTICLE_LEVEL,
    "article": ARTICLE_LEVEL,
}
_CJK_LEVELS = {
    "编": 1,
    "編": 1,
    "部": 1,
    "部分": 1,
    "章": 2,
    "节": 3,
    "節": 3,
    "条": ARTICLE_LEVEL,
    "條": ARTICLE_LEVEL,
}
_WORDS = "|".join(form for word in _WORD_LEVELS for form in (word.capitalize(), word.upper()))
_ROMAN = r"(?=[IVXLCDM])M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})"
_ORDINALS = "nhất|hai|ba|tư|năm|sáu|bảy|tám|chín|mười"
_NUMBER = rf"\d{{1,4}}(?:\.\d{{1,3}})*[a-zđ]?|{_ROMAN}|[Tt]hứ (?:{_ORDINALS})|THỨ (?:{_ORDINALS.upper()})"
_SPACED_LINE = re.compile(rf"^(?P<label>(?P<word>{_WORDS}) (?P<number>{_NUMBER}))(?!\w)(?P<rest>[^\n]*)$", re.MULTILINE)
_CJK_NOT_HEADING = "的之第规規所及和或与與至、，；分件约約款例門门长長队隊辑輯号號にのをはがでとかまも"
"""After the unit, these continue a sentence or another word (第三条件, 第五条的), not a heading."""
_CJK_LINE = re.compile(
    r"^(?P<label>第 ?(?P<number>[0-9０-９〇零一二三四五六七八九十百千两]+) ?"
    r"(?P<word>部分|[编編部章节節条條])(?:の[0-9０-９一二三四五六七八九十]+)?)"
    rf"(?![{_CJK_NOT_HEADING}])(?P<rest>[^\n]*)$",
    re.MULTILINE,
)
_TITLE_MARK = re.compile(r"\s*[.:)\-–—]")
_LIST_ITEM = re.compile(r"\w{1,2}[.)]")
_ONLY_PAGE_NUMBER = re.compile(r"[\s\d.…·]*")
_UNFINISHED = (",", ";", "，", "；", "、")
_SENTENCE_ENDS = (".", "!", "?", ";", ",", ":", "。", "！", "？", "；", "，")
_CJK_SENTENCE = re.compile(r"[，。；]")


@dataclass(frozen=True, slots=True)
class Heading:
    offset: int
    """Start of its line in the text."""
    end: int
    """End of the heading in the text: the end of its last line, or of the label when text follows it."""
    level: int
    """1 is the top."""
    text: str
    """Without `#`, on one line, at most `MAX_HEADING_CHARS` characters."""


@dataclass(frozen=True, slots=True)
class _Found:
    heading: Heading
    label: tuple[int, str]
    """Level and number: what an entry of the contents and the chapter it names have in common."""
    inline: bool
    """The section's text starts on the heading's own line."""


def find_headings(text: str) -> list[Heading]:
    """The headings of a normalized text, in order; empty when it has no recognizable structure."""
    fences = fenced_spans(text)
    markdown = _markdown_headings(text, fences)
    if markdown:
        return markdown
    found = [item for item in _numbered_lines(text) if not _inside(item.heading.offset, fences)]
    return _without_running_headers(_without_contents(text, found))


def with_heading(heading: str, content: str) -> str:
    """What is embedded, keyword-indexed, and reranked for a chunk: its section's name, then its text."""
    return f"{heading}\n{content}" if heading else content


def starts_with_section_word(text: str) -> bool:
    return bool(_SPACED_LINE.match(text) or _CJK_LINE.match(text))


def fenced_spans(text: str) -> list[tuple[int, int]]:
    """Start and end offsets of closed code fences, their marker lines included."""
    spans: list[tuple[int, int]] = []
    opening: re.Match[str] | None = None
    for match in _FENCE.finditer(text):
        if opening is None:
            opening = match
        elif match[1].startswith(opening[1]) and not match[2].strip():
            spans.append((opening.start(), match.end()))
            opening = None
    return spans


def _inside(offset: int, spans: Sequence[tuple[int, int]]) -> bool:
    return any(start <= offset < end for start, end in spans)


def _cut(text: str) -> str:
    return " ".join(text.split())[:MAX_HEADING_CHARS].rstrip()


def _markdown_headings(text: str, fences: Sequence[tuple[int, int]]) -> list[Heading]:
    return [
        Heading(match.start(), match.end(), len(match[1]), _cut(match[2]))
        for match in _MARKDOWN.finditer(text)
        if match[2].strip() and not _inside(match.start(), fences)
    ]


# ---------- section words ----------


def _numbered_lines(text: str) -> Iterator[_Found]:
    matches = [*_SPACED_LINE.finditer(text), *_CJK_LINE.finditer(text)]
    for match in sorted(matches, key=lambda m: m.start()):
        found = _spaced_heading(text, match) if match.re is _SPACED_LINE else _cjk_heading(match)
        if found is not None:
            yield found


def _spaced_heading(text: str, match: re.Match[str]) -> _Found | None:
    """A heading in a script with spaces, or None when the line reads as a sentence."""
    level = _WORD_LEVELS[match["word"].lower()]
    line, rest = match.group(), match["rest"]
    following = _following_lines(text, match.end())
    wraps = bool(following) and _continues(following[0])
    if rest and not _TITLE_MARK.match(rest):
        sentence = not _starts_a_title(rest) or line.endswith((".", *_UNFINISHED)) or wraps
        return None if sentence or len(line) > MAX_HEADING_CHARS else _found(match, level, match.end(), line)

    paragraph = len(line) > MAX_HEADING_CHARS or line.endswith(_UNFINISHED)
    if wraps:
        paragraph = paragraph or following[0].endswith(_UNFINISHED) or (len(following) > 1 and _continues(following[1]))
        paragraph = paragraph or (level == ARTICLE_LEVEL and following[0].endswith("."))
    if paragraph:
        return _found(match, level, match.end("label"), match["label"], inline=True) if level == ARTICLE_LEVEL else None
    if wraps or (not rest and following and _is_capital_title(following[0])):
        end = match.end() + 1 + len(following[0])
        return _found(match, level, end, f"{line} {following[0]}")
    inline = level == ARTICLE_LEVEL and line.endswith(".") and not line.endswith("..") and bool(rest.strip(" .:"))
    return _found(match, level, match.end(), line, inline=inline)


def _cjk_heading(match: re.Match[str]) -> _Found | None:
    level = _CJK_LEVELS[match["word"]]
    line = match.group()
    if level == ARTICLE_LEVEL and (len(line) > MAX_HEADING_CHARS or _CJK_SENTENCE.search(match["rest"])):
        return _found(match, level, match.end("label"), match["label"], inline=True)
    if len(line) > MAX_HEADING_CHARS or line.endswith(_UNFINISHED):
        return None
    return _found(match, level, match.end(), line)


def _found(match: re.Match[str], level: int, end: int, text: str, *, inline: bool = False) -> _Found:
    return _Found(Heading(match.start(), end, level, _cut(text)), (level, match["number"].lower()), inline)


def _following_lines(text: str, end: int) -> list[str]:
    """At most two lines right after the one ending at `end`, up to the first blank one."""
    lines: list[str] = []
    while len(lines) < 2 and end < len(text):
        stop = text.find("\n", end + 1)
        stop = len(text) if stop < 0 else stop
        line = text[end + 1 : stop]
        if not line.strip():
            break
        lines.append(line)
        end = stop
    return lines


def _continues(line: str) -> bool:
    """The line goes on with the one before it: lower case, and not a list item such as `a) ...`."""
    return line[0].islower() and not _LIST_ITEM.match(line)


def _starts_a_title(rest: str) -> bool:
    first = rest.lstrip()[:1]
    return first.isupper() or first.isdigit() or first in {"(", '"', "“"}


def _is_capital_title(line: str) -> bool:
    """The name of a chapter on the line under its number, as laws print it: "QUY ĐỊNH CHUNG"."""
    return line.isupper() and len(line) <= MAX_HEADING_CHARS and not starts_with_section_word(line)


# ---------- tables of contents and page headers ----------


def _without_contents(text: str, found: Sequence[_Found]) -> list[Heading]:
    kept: list[_Found] = []
    run: list[_Found] = []
    listed: set[tuple[int, str]] = set()
    for item in found:
        if run and not _nothing_between(text, run[-1], item):
            kept.extend(_real_headings(run, listed))
            run = []
        run.append(item)
    kept.extend(_real_headings(run, listed))
    return [item.heading for item in kept]


def _nothing_between(text: str, left: _Found, right: _Found) -> bool:
    """No text between two headings except a page number or the rest of a title that wrapped."""
    if left.inline:
        return False
    if right.heading.offset - left.heading.end > 2 * MAX_HEADING_CHARS:
        return False
    lines = text[left.heading.end : right.heading.offset].split("\n")
    lines = [line for line in lines if not _ONLY_PAGE_NUMBER.fullmatch(line)]
    if not lines:
        return True
    gap = lines[0]
    if len(lines) > 1 or len(gap) > MAX_HEADING_CHARS or gap.endswith(_SENTENCE_ENDS):
        return False
    return gap[0].islower() or left.heading.end - left.heading.offset >= MIN_WRAPPING_LINE_CHARS


def _real_headings(run: Sequence[_Found], listed: set[tuple[int, str]]) -> Sequence[_Found]:
    """The headings of a run without text between them that are not entries of a table of contents.

    `listed` holds the labels seen before the run; those of the run are added to it.
    """
    start = len(run) - 1
    while start > 0 and run[start - 1].heading.level < run[start].heading.level:
        start -= 1
    listed.update(item.label for item in run[:start])
    chain = run[start:]
    repeated = all(item.label in listed for item in chain)
    listed.update(item.label for item in chain)
    if len(run) < MIN_CONTENTS_ENTRIES or start == 0:
        return run
    return chain if repeated else ()


def _without_running_headers(headings: Sequence[Heading]) -> list[Heading]:
    kept: list[Heading] = []
    current: dict[int, str] = {}
    for heading in headings:
        if current.get(heading.level) == heading.text:
            continue
        current = {level: text for level, text in current.items() if level < heading.level}
        current[heading.level] = heading.text
        kept.append(heading)
    return kept
