"""
Which legal sources does a question name?

    "Under which provisions of the Bharatiya Nyaya Sanhita ..."  -> BNS
    "punishment for cheque bounce under the NI Act"              -> NI Act
    "essentials of a valid contract under the Contract Act"      -> indian-contract-act

The search uses this to look inside the named Act as well as across all
sources, because a general search for a long question ("my client is booked
for cheating over a land deal ...") is easily pulled towards other Acts that
share words like "charged" or "land".

Matching is on the distinctive words of each active source's title (stop
words such as "the", "act", "of", "india" and years are ignored), plus
common abbreviations. Titles are cached for a minute.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Iterable

from sqlalchemy import text
from sqlalchemy.orm import Session

_GENERIC = {
    "the", "of", "and", "act", "acts", "india", "indian", "code", "rules", "law", "laws",
    "amendment", "amended", "new", "a", "an", "in", "for", "to", "on", "by", "at",
}

# Abbreviation -> words that must appear in the source title.
ALIASES: dict[str, tuple[str, ...]] = {
    "bns": ("nyaya", "sanhita"),
    "bnss": ("nagarik", "suraksha"),
    "bsa": ("sakshya", "adhiniyam"),
    "cpc": ("civil", "procedure"),
    "ni act": ("negotiable", "instruments"),
    "cheque bounce": ("negotiable", "instruments"),
    "dishonour of cheque": ("negotiable", "instruments"),
    "rti": ("right", "information"),
    "pocso": ("children", "sexual", "offences"),
    "posh": ("sexual", "harassment", "workplace"),
    "dpdp": ("digital", "personal", "data"),
    "dpdpa": ("digital", "personal", "data"),
    "it act": ("information", "technology"),
    "hma": ("hindu", "marriage"),
    "hsa": ("hindu", "succession"),
    "tpa": ("transfer", "property"),
    "sra": ("specific", "relief"),
    "dv act": ("domestic", "violence"),
    "copra": ("consumer", "protection"),
    "constitution": ("constitution",),
}

_WORD = re.compile(r"[a-z0-9]+")
_TTL_SECONDS = 60.0
_cache: tuple[float, list[tuple[str, frozenset[str]]]] | None = None
_lock = threading.Lock()

_TITLES_SQL = text("""
    SELECT DISTINCT s.id::text AS id, s.title
    FROM knowledge_sources s
    JOIN source_versions v ON v.source_id = s.id
    WHERE v.status = 'active'
""")


def words(value: str) -> list[str]:
    return _WORD.findall((value or "").lower().replace("-", " "))


def distinctive_words(title: str) -> frozenset[str]:
    """'Bharatiya Nyaya Sanhita, 2023' -> {'bharatiya', 'nyaya', 'sanhita'}."""
    return frozenset(w for w in words(title) if w not in _GENERIC and not w.isdigit() and len(w) > 1)


def match_sources(question: str, sources: Iterable[tuple[str, frozenset[str]]]) -> list[str]:
    """Ids of the sources whose title (or a known abbreviation) the question names."""
    q_words = set(words(question))
    q_text = " " + " ".join(words(question)) + " "
    required: list[frozenset[str]] = []
    for alias, needed in ALIASES.items():
        if f" {alias} " in q_text:
            required.append(frozenset(needed))
    hits = []
    for source_id, title_words in sources:
        if not title_words:
            continue
        named = title_words <= q_words
        aliased = any(need <= title_words for need in required)
        if named or aliased:
            hits.append(source_id)
    # A question naming one Act also matches broader titles by accident
    # ("Hindu Marriage Act" contains "hindu", which "Hindu Succession" shares
    # only partly, so that one is not matched). Keep at most three.
    return hits[:3]


def _titles(db: Session) -> list[tuple[str, frozenset[str]]]:
    global _cache
    now = time.monotonic()
    with _lock:
        if _cache is not None and now - _cache[0] < _TTL_SECONDS:
            return _cache[1]
    rows = db.execute(_TITLES_SQL).all()
    titles = [(row.id, distinctive_words(row.title)) for row in rows]
    with _lock:
        _cache = (now, titles)
    return titles


def mentioned_source_ids(db: Session, question: str) -> list[str]:
    try:
        return match_sources(question, _titles(db))
    except Exception:  # never let scoping break the search itself
        db.rollback()
        return []


_TITLE_PHRASE = re.compile(
    r"\b(?:the\s+)?(?:[A-Z][\w-]*\s+){0,5}(?:Act|Sanhita|Adhiniyam|Code|Constitution)\b(?:,?\s*\d{4})?"
    r"(?:\s+of\s+India)?")
_ALIAS_RE = re.compile(r"\b(" + "|".join(re.escape(a) for a in sorted(ALIASES, key=len, reverse=True)) + r")\b", re.I)


def strip_act_names(question: str) -> str:
    """
    Remove the Act's own name from the question for a search INSIDE that Act.

    Every page of an Act carries its name (title page, running headers), so
    "under the Bharatiya Nyaya Sanhita" makes those pages rank first. The
    topic words ("cheating", "punishment") are what should decide.
    Falls back to the original question if almost nothing would be left.
    """
    cleaned = _TITLE_PHRASE.sub(" ", question)
    cleaned = _ALIAS_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\b(under|of|in|as per|according to)\s+(?=[,.?!]|$)", " ", cleaned, flags=re.I)
    cleaned = " ".join(cleaned.split())
    return cleaned if len(words(cleaned)) >= 3 else question


def clear_cache() -> None:
    global _cache
    with _lock:
        _cache = None
