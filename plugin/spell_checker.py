# -*- coding: utf-8 -*-
from __future__ import annotations

import asyncio
from typing import Dict, List, Optional, Tuple

from pyflowlauncher import Plugin, Result, api
from pyflowlauncher.launcher import FlowLauncherV2

from plugin.dictionary import DictionaryService
from plugin.engine import SpellCheckEngine, SpellCheckResult

ICON_APP = "assets/icon.png"
ICON_SUCCESS = "assets/success.png"
ICON_SUGGESTION = "assets/suggestion.png"
ICON_FAILURE = "assets/failure.png"

# Flow Launcher's JsonRPCPluginV2 deserializes `"Preview": null` into C#'s
# `Result.Preview = null`, which causes `ResultViewModel.LoadPreviewImageAsync`
# to fail and leaves the preview pane stuck on a gray loading placeholder.
# Providing an explicit PreviewInfo object lets Flow fall back to `IcoPath`.
DEFAULT_PREVIEW = {
    "PreviewImagePath": None,
    "Description": None,
    "IsMedia": False,
}

plugin = Plugin(launcher=FlowLauncherV2())
engine = SpellCheckEngine()
dictionary = DictionaryService()


def parse_query(raw_query: str) -> Tuple[Optional[str], List[str]]:
    """Parse definition flags (-d, -dw) and extract word tokens without mutating state."""
    definition_mode: Optional[str] = None
    words: List[str] = []

    for token in raw_query.split():
        lowered = token.lower()
        if lowered == "-dw":
            definition_mode = "wikipedia"
        elif lowered == "-d":
            if definition_mode != "wikipedia":
                definition_mode = "offline"
        else:
            words.append(token)

    return definition_mode, words


def _copy_action(text: str):
    return api.copy_to_clipboard(text, direct_copy=True, show_default_notification=True)


async def _fetch_definitions(
    definition_mode: Optional[str],
    checks: List[SpellCheckResult],
) -> Dict[str, str]:
    if definition_mode is None:
        return {}

    target_words: List[str] = []
    seen = set()
    for item in checks:
        target = item.cleaned if item.is_correct else item.correction
        if target:
            key = target.lower()
            if key not in seen:
                seen.add(key)
                target_words.append(target)

    if not target_words:
        return {}

    if definition_mode == "offline":
        definitions: Dict[str, str] = {}
        for word in target_words:
            defn = dictionary.lookup_offline(word)
            definitions[word.lower()] = (
                defn
                if defn is not None
                else "No offline definition found (use -dw for Wikipedia)."
            )
        return definitions

    # Wikipedia lookups run concurrently in worker threads so Flow Launcher can cancel stale queries.
    tasks = [asyncio.to_thread(dictionary.lookup_wikipedia, word) for word in target_words]
    results = await asyncio.gather(*tasks)
    return {word.lower(): summary for word, summary in zip(target_words, results)}


def _build_result_item(
    check: SpellCheckResult,
    definition_mode: Optional[str],
    definitions: Dict[str, str],
    score: int,
) -> Result:
    if check.is_correct:
        word = check.cleaned
        subtitle = (
            definitions.get(word.lower(), "")
            if definition_mode is not None
            else f"Press Enter to copy '{word}'"
        )
        return Result(
            title=f"'{word}' is spelled correctly.",
            subtitle=subtitle,
            icon=ICON_SUCCESS,
            score=score,
            copy_text=word,
            preview=DEFAULT_PREVIEW,
        ).add_action(_copy_action(word))

    if check.correction:
        top = check.correction
        if check.alternatives:
            alts_display = ", ".join(check.alternatives)
            title = f"Did you mean '{top}'? ({alts_display})"
            default_subtitle = (
                f"Press Enter to copy '{top}' · Right-click for other suggestions"
            )
        else:
            title = f"Did you mean '{top}'?"
            default_subtitle = f"Press Enter to copy '{top}'"

        subtitle = (
            f"{top}: {definitions.get(top.lower(), '')}"
            if definition_mode is not None
            else default_subtitle
        )

        return Result(
            title=title,
            subtitle=subtitle,
            icon=ICON_SUGGESTION,
            score=score,
            copy_text=top,
            context_data=list(check.alternatives) if check.alternatives else None,
            preview=DEFAULT_PREVIEW,
        ).add_action(_copy_action(top))

    return Result(
        title=f"'{check.cleaned}' is misspelled (no suggestions available).",
        subtitle="No matching English word found.",
        icon=ICON_FAILURE,
        score=score,
        preview=DEFAULT_PREVIEW,
    )


@plugin.on_method
async def query(query: str) -> List[Result]:
    definition_mode, tokens = parse_query(query or "")

    if not tokens:
        if definition_mode == "offline":
            return [
                Result(
                    title="Enter a word to check spelling with offline definitions.",
                    subtitle="Example: spell -d accommodate",
                    icon=ICON_APP,
                    preview=DEFAULT_PREVIEW,
                )
            ]
        if definition_mode == "wikipedia":
            return [
                Result(
                    title="Enter a word to check spelling with Wikipedia summaries.",
                    subtitle="Example: spell -dw algorithm",
                    icon=ICON_APP,
                    preview=DEFAULT_PREVIEW,
                )
            ]
        return [
            Result(
                title="Enter one or more words to check spelling.",
                subtitle="Use -d for instant offline definitions, or -dw for Wikipedia.",
                icon=ICON_APP,
                preview=DEFAULT_PREVIEW,
            )
        ]

    checks: List[SpellCheckResult] = []
    for token in tokens:
        checked = engine.check_word(token)
        if checked is not None:
            checks.append(checked)

    if not checks:
        return [
            Result(
                title="Please enter valid text to check.",
                subtitle="Punctuation-only input has no words to spellcheck.",
                icon=ICON_FAILURE,
                preview=DEFAULT_PREVIEW,
            )
        ]

    definitions = await _fetch_definitions(definition_mode, checks)

    base_score = 10000
    return [
        _build_result_item(check, definition_mode, definitions, score=base_score - idx)
        for idx, check in enumerate(checks)
    ]


@plugin.on_method
def context_menu(data) -> List[Result]:
    if not isinstance(data, list):
        return []
    return [
        Result(
            title=alt,
            subtitle=f"Copy suggestion '{alt}'",
            icon=ICON_SUGGESTION,
            copy_text=alt,
            preview=DEFAULT_PREVIEW,
        ).add_action(_copy_action(alt))
        for alt in data
        if isinstance(alt, str)
    ]


def run() -> None:
    engine.warmup()
    try:
        plugin.run()
    finally:
        dictionary.close()
