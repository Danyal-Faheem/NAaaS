"""Shared text helpers: word tokens, folding, sentences, paragraphs.

Pure stdlib + normalise.py.
"""
import re
import unicodedata

from .normalise import normalise

ARABIC_SCRIPT = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")


def _is_word_char(ch):
    if ch.isspace():
        return False
    return unicodedata.category(ch)[0] not in "PS"


def word_spans(s):
    """(start, end) of word tokens. Punctuation and symbols separate words and are not returned."""
    out, i, n = [], 0, len(s)
    while i < n:
        if _is_word_char(s[i]):
            j = i + 1
            while j < n and _is_word_char(s[j]):
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def fold_token(tok):
    """NFKD, drop combining marks, then the Urdu normaliser (so decomposed yeh/kaf are caught), lower-case."""
    t = unicodedata.normalize("NFKD", tok)
    t = "".join(c for c in t if unicodedata.category(c) not in ("Mn", "Cf"))
    t = normalise(t)
    return unicodedata.normalize("NFC", t).lower()


def fold_phrase(s):
    return " ".join(fold_token(s[a:b]) for a, b in word_spans(s))


# Urdu level words that Wikidata puts at the start or end of a place label ("ضلع X", "X تعلقہ").
URDU_LEVEL_WORDS = ("ضلع", "تحصیل", "تعلقہ", "تعلقه", "ڈویژن")


def strip_urdu_level(label):
    """Bare name of an Urdu place label with one leading or trailing level word removed, or None when the label
    has no level word or nothing is left. Used only to add extra Urdu keys. fold_phrase itself is unchanged,
    because it also builds the level-word table, the cue sets and the alias keys."""
    spans = word_spans(label)
    if len(spans) < 2:
        return None
    level = {fold_phrase(w) for w in URDU_LEVEL_WORDS}
    first = fold_token(label[spans[0][0]:spans[0][1]])
    last = fold_token(label[spans[-1][0]:spans[-1][1]])
    if first in level:
        rest = spans[1:]
    elif last in level:
        rest = spans[:-1]
    else:
        return None
    return " ".join(label[a:b] for a, b in rest)


def sentence_spans(s):
    """Sentence (start, end) spans split at . ! ? ۔ ؟ and newlines."""
    spans, start = [], 0
    for m in re.finditer(r"[.!?۔؟]+\s+|\n+", s):
        spans.append((start, m.end()))
        start = m.end()
    if start < len(s):
        spans.append((start, len(s)))
    return spans


def paragraphs(s):
    """(start, end) of non-empty paragraphs split on newlines."""
    out, pos = [], 0
    for part in s.split("\n"):
        if part.strip():
            lead = len(part) - len(part.lstrip())
            out.append((pos + lead, pos + len(part.rstrip())))
        pos += len(part) + 1
    return out
