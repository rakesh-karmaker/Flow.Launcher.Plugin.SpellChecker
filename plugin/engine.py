# -*- coding: utf-8 -*-
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, Iterable, List, Optional, Set, Tuple

from spellchecker import SpellChecker

ASCII_ALPHA = "abcdefghijklmnopqrstuvwxyz'"
EDGE_PUNCTUATION = ".,!?;:\"'()[]{}<>-–—/\\|@#$%^&*+=~`"
MAX_ALTERNATIVES = 5


@dataclass(frozen=True)
class SpellCheckResult:
    original: str
    cleaned: str
    is_correct: bool
    correction: Optional[str] = None
    alternatives: Tuple[str, ...] = ()


def clean_token(token: str) -> str:
    """Strip surrounding punctuation while preserving internal apostrophes/hyphens."""
    return token.strip(EDGE_PUNCTUATION)


def _remove_diacritics(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _is_numeric_token(text: str) -> bool:
    stripped = text.replace(",", "").replace(".", "").replace("-", "").replace("+", "")
    return bool(stripped) and stripped.isdigit()


def _edit_distance_1(word: str, alphabet: str) -> Set[str]:
    splits = [(word[:i], word[i:]) for i in range(len(word) + 1)]
    deletes = [L + R[1:] for L, R in splits if R]
    transposes = [L + R[1] + R[0] + R[2:] for L, R in splits if len(R) > 1]
    replaces = [L + c + R[1:] for L, R in splits if R for c in alphabet]
    inserts = [L + c + R for L, R in splits for c in alphabet]
    return set(deletes + transposes + replaces + inserts)


class SpellCheckEngine:
    """Fast pure-Python spellchecker backed by pyspellchecker's English corpus."""

    def __init__(self, max_alternatives: int = MAX_ALTERNATIVES) -> None:
        self._max_alternatives = max_alternatives
        self._checker: Optional[SpellChecker] = None
        self._dictionary: Dict[str, int] = {}
        self._full_alphabet: str = ASCII_ALPHA

    def _ensure_loaded(self) -> None:
        if self._checker is not None:
            return
        checker = SpellChecker(language="en")
        self._checker = checker
        self._dictionary = checker.word_frequency.dictionary
        self._full_alphabet = "".join(sorted(checker.word_frequency.letters))

    def warmup(self) -> None:
        """Pre-load the English dictionary into memory."""
        self._ensure_loaded()

    def _rank_candidates(self, word_lower: str, candidates: Iterable[str]) -> List[str]:
        freq = self._dictionary
        word_no_accents = _remove_diacritics(word_lower)

        def sort_key(cand: str) -> Tuple[int, int]:
            exact_no_accent = 1 if _remove_diacritics(cand) == word_no_accents else 0
            return (exact_no_accent, freq.get(cand, 0))

        return sorted(candidates, key=sort_key, reverse=True)

    @lru_cache(maxsize=2048)
    def _lookup_lower(self, word_lower: str) -> Tuple[bool, Optional[str], Tuple[str, ...]]:
        self._ensure_loaded()
        dictionary = self._dictionary
        dict_keys = dictionary.keys()

        if word_lower in dict_keys or _is_numeric_token(word_lower):
            return (True, word_lower, ())

        # Handle hyphenated words when every segment is a valid English word
        if "-" in word_lower:
            parts = [p for p in word_lower.split("-") if p]
            if parts and all(p in dict_keys or _is_numeric_token(p) for p in parts):
                return (True, word_lower, ())

        # Fast edit-distance-1 check (include accented corpus letters for full coverage)
        ed1_full = _edit_distance_1(word_lower, self._full_alphabet)
        matches = ed1_full & dict_keys

        # Fast edit-distance-2 check using compact ASCII alphabet (+ any unique word chars)
        # Avoids pyspellchecker's ~620ms duplicate overhead while staying 100% pure Python.
        if not matches and len(word_lower) <= 24:
            extra_chars = "".join(ch for ch in set(word_lower) if ch not in ASCII_ALPHA)
            ed2_alpha = ASCII_ALPHA + extra_chars
            ed1_compact = _edit_distance_1(word_lower, ed2_alpha)
            found: Set[str] = set()
            for cand in ed1_compact:
                found |= _edit_distance_1(cand, ed2_alpha) & dict_keys
            matches = found

        if not matches:
            return (False, None, ())

        ranked = self._rank_candidates(word_lower, matches)
        best = ranked[0]
        alternatives = tuple(ranked[1 : 1 + self._max_alternatives])
        return (False, best, alternatives)

    def check_word(self, token: str) -> Optional[SpellCheckResult]:
        cleaned = clean_token(token)
        if not cleaned:
            return None

        is_correct, correction, alternatives = self._lookup_lower(cleaned.lower())
        return SpellCheckResult(
            original=token,
            cleaned=cleaned,
            is_correct=is_correct,
            correction=correction,
            alternatives=alternatives,
        )
