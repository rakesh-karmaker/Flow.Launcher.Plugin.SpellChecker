# Spell Checker (Flow.Launcher.Plugin.SpellChecker)

A fast, zero-setup [Flow Launcher](https://github.com/Flow-Launcher/Flow.Launcher) `python_v2` plugin that checks spelling, suggests ranked corrections, and provides instant offline definitions or Wikipedia summaries.

![screenshot](assets/demo.png)

## Features

- **Fast `python_v2` persistent runtime:** Keeps the English dictionary warm in memory for millisecond query responses.
- **Zero-setup offline definitions (`-d`):** Bundled with a compact SQLite WordNet 3.0 dictionary (~83,000 English words, `< 1 ms` lookup, no `nltk` download needed).
- **Wikipedia summaries (`-dw`):** Lightweight stdlib lookup against the Wikipedia REST Summary API with in-memory caching and timeouts.
- **Clean multi-word results:** Shows one clickable row per word so multi-word queries stay uncluttered. Right-click (or `Shift+Enter`) on any misspelled word to pick from alternative suggestions.
- **100% pure Python:** No native binaries or extra setup required.

## Requirements

- **Flow Launcher 1.19.0 or later** (for `python_v2` support)
- **Python 3.8 or later** (managed automatically by Flow Launcher)

## Installation

### From Flow Launcher Plugin Store (Recommended)

```text
pm install Spell Checker
```

### Manual / Development Install

Open a terminal inside the plugin folder and install the two pure-Python dependencies:

```bash
pip install -r requirements.txt -t ./lib
```

Then restart Flow Launcher.

## Usage

| Query | Description |
| --- | --- |
| `spell {words}` | Check spelling and suggest ranked corrections |
| `spell -d {words}` | Check spelling and show instant offline dictionary definitions |
| `spell -dw {words}` | Check spelling and show one-sentence Wikipedia summaries |

Flags (`-d`, `-dw`) can be placed anywhere in the query. Pressing `Enter` (or `Ctrl+C`) copies the word or top suggestion to your clipboard. Right-click a misspelled result to copy alternative suggestions.

### Examples

- `spell death`
- `spell accomodate`
- `spell hello, world!`
- `spell -d algorithm`
- `spell -d accomodate`
- `spell -dw serendipity`

## Attribution

Offline definitions in `data/dictionary.db` are derived from Princeton University's WordNet 3.0 (see [data/WORDNET_LICENSE.txt](data/WORDNET_LICENSE.txt)).

## Problems, Errors & Feature Requests

Open an issue in [this repository](https://github.com/rakesh-karmaker/Flow.Launcher.Plugin.SpellChecker/issues).
