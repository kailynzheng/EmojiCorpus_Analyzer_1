"""Shared position-aware computations for collocation and network analysis."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
import unicodedata

import pandas as pd

from .statistics import association_scores
from .tokenization import EMOJI_TYPES, PositionTokenizer, TokenRecord


NODE_TYPES = {"word", "latin", "number", "han_character"}


def _eligible(token: TokenRecord, stopwords: set[str], include_emoji_nodes: bool) -> bool:
    if token.text and all(unicodedata.category(char) == "Cf" for char in token.text):
        return False
    if token.text in stopwords:
        return False
    if token.token_type in EMOJI_TYPES:
        return include_emoji_nodes
    return token.token_type in NODE_TYPES


def _token_kind(token_type: str) -> str:
    if token_type == "platform_emoji":
        return "Platform emoji"
    if token_type == "unicode_emoji":
        return "Unicode Emoji"
    if token_type == "han_character":
        return "汉字"
    return "词语"


def _center_token(tokens: list[TokenRecord], char_start: int, char_end: int) -> TokenRecord | None:
    exact = next(
        (
            token for token in tokens
            if token.char_start == int(char_start)
            and token.char_end == int(char_end)
            and token.token_type in EMOJI_TYPES
        ),
        None,
    )
    if exact:
        return exact
    return next(
        (
            token for token in tokens
            if token.char_start <= int(char_start) < token.char_end
            and token.token_type in EMOJI_TYPES
        ),
        None,
    )


def collocation_counts(
    occurrence_frame: pd.DataFrame,
    token_rows: Mapping[int, list[TokenRecord]],
    left_window: int,
    right_window: int,
    stopwords: Iterable[str] = (),
    include_emoji_nodes: bool = False,
) -> tuple[Counter[tuple[str, str]], Counter[tuple[str, str]]]:
    """Count collocates using unfiltered original token indexes.

    Punctuation, stopwords and excluded Emoji consume window distance. They are
    filtered only after the positional window has been selected.
    """

    blocked = set(stopwords)
    left_counts: Counter[tuple[str, str]] = Counter()
    right_counts: Counter[tuple[str, str]] = Counter()
    for row in occurrence_frame.itertuples(index=False):
        tokens = token_rows.get(int(row.text_id), [])
        center = _center_token(tokens, int(row.char_start), int(row.char_end))
        if center is None:
            continue
        for token in tokens:
            if token.sentence_index != center.sentence_index:
                continue
            distance = token.token_index - center.token_index
            if -left_window <= distance < 0 and _eligible(token, blocked, include_emoji_nodes):
                left_counts[(token.text, token.token_type)] += 1
            elif 0 < distance <= right_window and _eligible(token, blocked, include_emoji_nodes):
                right_counts[(token.text, token.token_type)] += 1
    return left_counts, right_counts


def count_marginal_tokens(
    token_rows: Mapping[int, list[TokenRecord]] | Iterable[list[TokenRecord]],
    stopwords: Iterable[str] = (),
    include_emoji_nodes: bool = False,
) -> tuple[Counter[tuple[str, str]], int]:
    """Count eligible corpus units with the same node/stopword definition."""

    blocked = set(stopwords)
    rows = token_rows.values() if isinstance(token_rows, Mapping) else token_rows
    counts: Counter[tuple[str, str]] = Counter()
    total = 0
    for tokens in rows:
        for token in tokens:
            if _eligible(token, blocked, include_emoji_nodes):
                counts[(token.text, token.token_type)] += 1
                total += 1
    return counts, total


def collocations_from_token_rows(
    occurrence_frame: pd.DataFrame,
    occurrence_token_rows: Mapping[int, list[TokenRecord]],
    left_window: int,
    right_window: int,
    marginal_counts: Mapping[tuple[str, str], int] | None = None,
    total_token_count: int | None = None,
    stopwords: Iterable[str] = (),
    include_emoji_nodes: bool = False,
) -> pd.DataFrame:
    """Return typed collocation statistics from the shared token stream."""

    left_counts, right_counts = collocation_counts(
        occurrence_frame, occurrence_token_rows, left_window, right_window,
        stopwords, include_emoji_nodes,
    )
    target_frequency = len(occurrence_frame)
    association_available = marginal_counts is not None and total_token_count is not None
    rows: list[dict[str, object]] = []
    for key in sorted(set(left_counts) | set(right_counts)):
        token_text, token_type = key
        cooccurrence = left_counts[key] + right_counts[key]
        # A partially built cache must never cause the KeyError seen in the old
        # implementation. Corpus frequency also cannot be below observed count.
        if association_available:
            marginal_frequency: int | None = max(cooccurrence, int(marginal_counts.get(key, 0)))
            denominator = max(int(total_token_count), target_frequency, marginal_frequency)
            scores = association_scores(cooccurrence, target_frequency, marginal_frequency, denominator)
        else:
            marginal_frequency = None
            scores = {"mi": float("nan"), "logdice": float("nan"), "t_score": float("nan")}
        rows.append({
            "搭配项": token_text,
            "类型": _token_kind(token_type),
            "内部类型": token_type,
            "共现次数": cooccurrence,
            "左侧次数": left_counts[key],
            "右侧次数": right_counts[key],
            "语料频数": marginal_frequency,
            "MI": scores["mi"],
            "LogDice": scores["logdice"],
            "t-score": scores["t_score"],
        })
    return pd.DataFrame(rows)


def collocations_from_occurrences(
    occurrence_frame: pd.DataFrame,
    corpus_texts: list[str],
    left_window: int,
    right_window: int,
    mode: str,
    include_topics: bool,
    marginal_counts: Mapping[str, int] | None = None,
    total_token_count: int | None = None,
) -> pd.DataFrame:
    """Compatibility wrapper for older callers and research notebooks."""

    verified: set[str] = set()
    for row in occurrence_frame.itertuples(index=False):
        content = str(row.content_display or "")
        value = content[int(row.char_start):int(row.char_end)]
        if value.startswith("[") and value.endswith("]"):
            verified.add(value)
    tokenizer = PositionTokenizer("jieba", verified_platform=verified)
    occurrences = occurrence_frame.copy()
    if "text_id" not in occurrences:
        occurrences["text_id"] = range(1, len(occurrences) + 1)
    occurrence_tokens = {
        int(row.text_id): tokenizer.tokenize(str(row.content_display or ""), mode, include_topics)
        for row in occurrences.itertuples(index=False)
    }
    if marginal_counts is None or total_token_count is None:
        corpus_tokens = [tokenizer.tokenize(str(text or ""), mode, include_topics) for text in corpus_texts]
        typed_marginal, total = count_marginal_tokens(corpus_tokens)
    else:
        typed_marginal: dict[tuple[str, str], int] = {}
        for tokens in occurrence_tokens.values():
            for token in tokens:
                typed_marginal[(token.text, token.token_type)] = int(marginal_counts.get(token.text, 0))
        total = int(total_token_count)
    return collocations_from_token_rows(
        occurrences, occurrence_tokens, left_window, right_window,
        typed_marginal, total,
    )
