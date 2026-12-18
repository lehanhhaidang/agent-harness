"""Keyword tokens shared by full-text indexing and query scoring, for Vietnamese, English, Chinese, Japanese.

Scripts written with spaces (Latin, including Vietnamese) split into words. Runs of Han,
Hiragana, and Katakana have no spaces, so they become overlapping character bigrams, and a
run of one character stays a unigram, the approach of the CJK analyzers in Lucene and
Elasticsearch. Input is normalized (NFC) and lower-cased first, so documents and queries
produce the same tokens.
"""

import re
import unicodedata

CJK_LETTERS = "\u3040-\u309f\u30a0-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f"
"""Hiragana, Katakana (with phonetic extensions and half-width), CJK ideographs (with extension A, compatibility)."""
_TOKEN = re.compile(rf"[{CJK_LETTERS}]+|[^\W{CJK_LETTERS}_]+")
"""A run of CJK characters, or a run of other word characters (letters and digits)."""
_CJK_RUN = re.compile(rf"[{CJK_LETTERS}]+")


def tokenize(text: str) -> list[str]:
    """Tokens in reading order. Punctuation and spaces separate tokens and are dropped."""
    tokens: list[str] = []
    for match in _TOKEN.finditer(unicodedata.normalize("NFC", text).lower()):
        run = match.group()
        if _CJK_RUN.fullmatch(run):
            tokens.extend(_bigrams(run))
        else:
            tokens.append(run)
    return tokens


def _bigrams(run: str) -> list[str]:
    if len(run) == 1:
        return [run]
    return [run[i : i + 2] for i in range(len(run) - 1)]
