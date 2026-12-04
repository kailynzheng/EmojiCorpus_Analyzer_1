"""Transparent statistical helpers for frequency, KWIC and collocation."""

from __future__ import annotations

import math
import re
from collections import Counter

import jieba
import regex

from .emoji_parser import BRACKET_RE, UNICODE_EMOJI_RE
from .preprocessing import MASKED_MENTION_RE, TOPIC_RE, URL_RE


def standardized_per_10k(actual_occurrences: int, text_count: int) -> float:
    return (actual_occurrences / text_count * 10_000) if text_count else 0.0


def kwic_lines(text: str, needle: str, window: int = 20) -> list[tuple[str, str, str]]:
    if not needle:
        return []
    result = []
    start = 0
    while True:
        index = text.find(needle, start)
        if index < 0:
            break
        left_units = regex.findall(r"\X", text[:index])
        right_units = regex.findall(r"\X", text[index + len(needle):])
        result.append(("".join(left_units[-window:]), text[index:index + len(needle)], "".join(right_units[:window])))
        start = index + max(1, len(needle))
    return result


def clean_for_tokenization(text: str, include_topics: bool) -> str:
    text = URL_RE.sub(" ", text or "")
    text = MASKED_MENTION_RE.sub(" ", text)
    if not include_topics:
        text = TOPIC_RE.sub(" ", text)
    return text


def tokenize_segment(text: str, mode: str = "word", include_topics: bool = False) -> list[str]:
    """Tokenize while keeping Emoji and punctuation as visible units."""

    text = clean_for_tokenization(text, include_topics)
    protected = regex.compile(f"({BRACKET_RE.pattern}|{UNICODE_EMOJI_RE.pattern})")
    tokens: list[str] = []
    for part in protected.split(text):
        if not part or part.isspace():
            continue
        if BRACKET_RE.fullmatch(part) or UNICODE_EMOJI_RE.fullmatch(part):
            tokens.append(part)
            continue
        if mode == "character":
            tokens.extend(ch for ch in part if not ch.isspace())
        else:
            tokens.extend(token.strip() for token in jieba.lcut(part, cut_all=False) if token.strip())
    return tokens


def association_scores(
    cooccurrence: int,
    target_frequency: int,
    collocate_frequency: int,
    total_tokens: int,
) -> dict[str, float]:
    if not all((cooccurrence, target_frequency, collocate_frequency, total_tokens)):
        return {"mi": 0.0, "logdice": 0.0, "t_score": 0.0}
    expected = target_frequency * collocate_frequency / total_tokens
    mi = math.log2(cooccurrence / expected) if expected else 0.0
    logdice = 14 + math.log2((2 * cooccurrence) / (target_frequency + collocate_frequency))
    t_score = (cooccurrence - expected) / math.sqrt(cooccurrence)
    return {"mi": mi, "logdice": logdice, "t_score": t_score}


def count_tokens(texts: list[str], mode: str, include_topics: bool) -> tuple[Counter[str], int]:
    counts: Counter[str] = Counter()
    total = 0
    for text in texts:
        tokens = tokenize_segment(text, mode, include_topics)
        counts.update(tokens)
        total += len(tokens)
    return counts, total

