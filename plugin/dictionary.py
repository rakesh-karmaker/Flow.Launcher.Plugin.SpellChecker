# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import re
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

USER_AGENT = (
    "FlowLauncher-SpellChecker/2.0 "
    "(https://github.com/rakesh-karmaker/Flow.Launcher.Plugin.SpellChecker)"
)
WIKIPEDIA_SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
WIKIPEDIA_TIMEOUT_SECONDS = 2.5
MAX_WIKI_CACHE_SIZE = 512
MAX_DEFINITION_LENGTH = 260

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def _lemma_candidates(word: str) -> List[str]:
    """Generate lightweight English morphological base-form candidates."""
    candidates: List[str] = []
    n = len(word)

    if n > 4 and word.endswith("ies"):
        candidates.append(word[:-3] + "y")
    if n > 4 and word.endswith("ied"):
        candidates.append(word[:-3] + "y")
    if n > 4 and word.endswith("ves"):
        candidates.append(word[:-3] + "f")
        candidates.append(word[:-3] + "fe")
    if n > 3 and word.endswith("es"):
        candidates.append(word[:-2])
        candidates.append(word[:-1])
    elif n > 2 and word.endswith("s") and not word.endswith("ss"):
        candidates.append(word[:-1])

    if n > 4 and word.endswith("ed"):
        stem = word[:-2]
        candidates.append(stem)
        candidates.append(word[:-1])  # loved -> love
        if len(stem) >= 3 and stem[-1] == stem[-2]:
            candidates.append(stem[:-1])  # stopped -> stop

    if n > 5 and word.endswith("ing"):
        stem = word[:-3]
        candidates.append(stem)
        candidates.append(stem + "e")  # making -> make
        if len(stem) >= 3 and stem[-1] == stem[-2]:
            candidates.append(stem[:-1])  # running -> run

    if n > 4 and word.endswith("ier"):
        candidates.append(word[:-3] + "y")
    elif n > 4 and word.endswith("er"):
        stem = word[:-2]
        candidates.append(stem)
        candidates.append(stem + "e")
        if len(stem) >= 3 and stem[-1] == stem[-2]:
            candidates.append(stem[:-1])

    if n > 5 and word.endswith("iest"):
        candidates.append(word[:-4] + "y")
    elif n > 5 and word.endswith("est"):
        stem = word[:-3]
        candidates.append(stem)
        candidates.append(stem + "e")
        if len(stem) >= 3 and stem[-1] == stem[-2]:
            candidates.append(stem[:-1])

    # Deduplicate while preserving order
    seen = {word}
    unique: List[str] = []
    for cand in candidates:
        if cand and cand not in seen:
            seen.add(cand)
            unique.append(cand)
    return unique


def _first_sentence(text: str) -> str:
    cleaned = " ".join(text.split())
    if not cleaned:
        return ""
    parts = _SENTENCE_SPLIT_RE.split(cleaned, maxsplit=1)
    sentence = parts[0].strip()
    if len(sentence) > MAX_DEFINITION_LENGTH:
        sentence = sentence[: MAX_DEFINITION_LENGTH - 3].rstrip() + "..."
    return sentence


class DictionaryService:
    """Fast offline SQLite WordNet dictionary + optional Wikipedia REST lookup."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        if db_path is None:
            db_path = Path(__file__).resolve().parent.parent / "data" / "dictionary.db"
        self._db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None
        self._lock = threading.Lock()
        self._wiki_cache: Dict[str, str] = {}

    def _get_connection(self) -> Optional[sqlite3.Connection]:
        if self._conn is not None:
            return self._conn
        if not self._db_path.is_file():
            return None
        uri = self._db_path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        self._conn = conn
        return conn

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _query_db(self, key: str) -> Optional[str]:
        with self._lock:
            conn = self._get_connection()
            if conn is None:
                return None
            row = conn.execute(
                "SELECT pos, definition FROM definitions WHERE word = ?",
                (key,),
            ).fetchone()
        if not row:
            return None
        pos, definition = row
        return f"({pos}.) {definition}"

    def lookup_offline(self, word: str) -> Optional[str]:
        """Look up a word in the bundled SQLite WordNet database (< 1 ms)."""
        key = word.strip().lower()
        if not key:
            return None

        result = self._query_db(key)
        if result is not None:
            return result

        for lemma in _lemma_candidates(key):
            result = self._query_db(lemma)
            if result is not None:
                return result

        return None

    def lookup_wikipedia(self, word: str) -> str:
        """Fetch a one-sentence summary via the Wikipedia REST API (stdlib only)."""
        key = word.strip().lower()
        if not key:
            return "No definition found."

        cached = self._wiki_cache.get(key)
        if cached is not None:
            return cached

        title = urllib.parse.quote(word.strip().replace(" ", "_"), safe="")
        url = WIKIPEDIA_SUMMARY_URL.format(title=title)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=WIKIPEDIA_TIMEOUT_SECONDS) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                result = "No Wikipedia definition found."
                self._cache_wiki(key, result)
                return result
            return f"Wikipedia lookup failed (HTTP {exc.code})."
        except (urllib.error.URLError, TimeoutError, OSError):
            return "Could not reach Wikipedia (offline or timed out)."
        except (ValueError, KeyError):
            return "No Wikipedia definition found."

        page_type = payload.get("type", "")
        extract = (payload.get("extract") or "").strip()

        if page_type == "disambiguation":
            result = f"Multiple Wikipedia topics match '{word}' (try a more specific term)."
        elif extract:
            result = _first_sentence(extract) or "No Wikipedia definition found."
        else:
            result = "No Wikipedia definition found."

        self._cache_wiki(key, result)
        return result

    def _cache_wiki(self, key: str, value: str) -> None:
        if len(self._wiki_cache) >= MAX_WIKI_CACHE_SIZE:
            # Evict oldest inserted entry (dict preserves insertion order in Python 3.7+)
            oldest_key = next(iter(self._wiki_cache))
            del self._wiki_cache[oldest_key]
        self._wiki_cache[key] = value
