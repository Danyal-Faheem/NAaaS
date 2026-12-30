"""Urdu normaliser for token strings.

Steps run in this order (STEPS lists them so callers can count per-rule changes):
  nfc          Unicode NFC, applied first so precomposed hamza/maddah letters survive
  zero_width   remove U+200B..U+200F and U+FEFF
  diacritics   remove U+064B..U+065F and U+0670
  yeh          U+064A and U+0649 -> U+06CC (Urdu yeh)
  kaf          U+0643 -> U+06A9 (keheh)
  heh          U+0647 -> U+06C1 (heh goal); only in steps(heh=True), which callers
               enable only when heh_condition() holds for the data
"""
import re
import unicodedata

_ZERO_WIDTH = re.compile("[​-‏﻿]")
_DIACRITICS = re.compile("[ً-ٰٟ]")

STEPS = [
    ("nfc", lambda s: unicodedata.normalize("NFC", s)),
    ("zero_width", lambda s: _ZERO_WIDTH.sub("", s)),
    ("diacritics", lambda s: _DIACRITICS.sub("", s)),
    ("yeh", lambda s: s.replace("ي", "ی").replace("ى", "ی")),
    ("kaf", lambda s: s.replace("ك", "ک")),
]
HEH_STEP = ("heh", lambda s: s.replace("ه", "ہ"))


def steps(heh=False):
    return STEPS + ([HEH_STEP] if heh else [])


def normalise(s, heh=False):
    for _, f in steps(heh):
        s = f(s)
    return s


def heh_condition(texts):
    """True only when both U+0647 (heh) and U+06C1 (heh goal) occur in the texts."""
    joined = "".join(texts)
    return "ه" in joined and "ہ" in joined
