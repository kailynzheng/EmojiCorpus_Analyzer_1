"""Deterministic text preprocessing used by every analysis page."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable


TOPIC_RE = re.compile(r"#([^#\r\n]{1,100})#")
REDNOTE_TOPIC_MARKER = "[话题]"
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
MASKED_MENTION_RE = re.compile(r"@用户")
SENTENCE_END_RE = re.compile(r"[。！？!?；;…\r\n]+")
LEXICAL_RE = re.compile(r"[\u3400-\u9fffA-Za-z0-9]")

COLLECTION_CHANNELS = {"auto", "热搜榜", "关键词搜索"}


def extract_topics(text: str) -> list[tuple[str, int, int]]:
    """Return searchable topic names with spans into the unmodified text."""

    topics = []
    for match in TOPIC_RE.finditer(text or ""):
        name = match.group(1)
        plain = name.removesuffix(REDNOTE_TOPIC_MARKER)
        topics.append((plain if plain.strip() else name, match.start(), match.end()))
    return topics


def split_source_labels(raw_value: str | None) -> tuple[str | None, list[str]]:
    """Separate collection channels from source-domain labels.

    The raw value is preserved elsewhere. No semantic domain is inferred.
    """

    labels = [part.strip() for part in (raw_value or "").split(",") if part.strip()]
    channel = next((part for part in labels if part in COLLECTION_CHANNELS), None)
    domains = list(dict.fromkeys(part for part in labels if part not in COLLECTION_CHANNELS))
    return channel, domains or ["未提供"]


def sentence_spans(text: str) -> list[tuple[int, int, int]]:
    """Return (sentence_index, start, end) spans including terminal punctuation."""

    text = text or ""
    spans: list[tuple[int, int, int]] = []
    start = 0
    index = 0
    for match in SENTENCE_END_RE.finditer(text):
        end = match.end()
        if end > start:
            spans.append((index, start, end))
            index += 1
        start = end
    if start < len(text) or not spans:
        spans.append((index, start, len(text)))
    return spans


def strip_non_companion_text(text: str, emoji_spans: Iterable[tuple[int, int]]) -> str:
    """Remove units excluded from the agreed 'accompanied by text' definition."""

    chars = list(text or "")
    for start, end in emoji_spans:
        for i in range(max(0, start), min(len(chars), end)):
            chars[i] = " "
    value = "".join(chars)
    value = TOPIC_RE.sub(" ", value)
    value = URL_RE.sub(" ", value)
    value = MASKED_MENTION_RE.sub(" ", value)
    return "".join(
        ch
        for ch in value
        if not ch.isspace()
        and not unicodedata.category(ch).startswith("P")
        and unicodedata.category(ch) != "Cf"
    )


def has_lexical_text(text: str, emoji_spans: Iterable[tuple[int, int]]) -> bool:
    return bool(LEXICAL_RE.search(strip_non_companion_text(text, emoji_spans)))

