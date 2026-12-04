"""Annotation and filtering for optional local research lexicons."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import pandas as pd

from .sentiment_lexicon import (
    annotate_frame as annotate_sentiment,
    lexicon_ready as sentiment_ready,
    sentiment_categories,
)


DLUT = "dlut"
LEXICON_LABELS = {
    DLUT: "DLUT Chinese Emotion Ontology",
}
FILTER_MODES = ["Annotate all", "Require any lexicon match", "Require all lexicon matches"]
EMOTION_NAMES = {
    "PA": "Joy", "PE": "Reassurance", "PD": "Respect", "PH": "Praise", "PG": "Trust",
    "PB": "Liking", "PK": "Good wishes", "NA": "Anger", "NB": "Sadness", "NJ": "Disappointment",
    "NH": "Guilt", "PF": "Longing", "NI": "Panic", "NC": "Fear", "NG": "Shame",
    "NE": "Frustration", "ND": "Disgust", "NN": "Reproach", "NK": "Jealousy", "NL": "Doubt",
    "PC": "Surprise",
}

DLUT_COLUMNS = [
    "sentiment_matched", "sentiment_categories", "sentiment_category_codes",
    "sentiment_strength", "sentiment_polarities", "sentiment_pos", "sentiment_senses",
]


def availability() -> dict[str, bool]:
    return {
        DLUT: sentiment_ready(),
    }


def label(key: str) -> str:
    return LEXICON_LABELS.get(key, key)


def categories(key: str) -> list[str]:
    if key == DLUT:
        return sentiment_categories()
    return []


def category_label(key: str, code: object) -> str:
    value = str(code).strip()
    return f"{value} · {EMOTION_NAMES[value]}" if key == DLUT and value in EMOTION_NAMES else value


def match_column(key: str) -> str:
    if key == DLUT:
        return "sentiment_matched"
    return f"{key}_matched"


def code_column(key: str) -> str:
    if key == DLUT:
        return "sentiment_category_codes"
    return f"{key}_codes"


def all_annotation_columns() -> list[str]:
    columns = list(DLUT_COLUMNS)
    return columns


def annotate_frame(frame: pd.DataFrame, word_column: str, selected: Iterable[str]) -> pd.DataFrame:
    result = frame.copy()
    for key in dict.fromkeys(selected):
        if key == DLUT:
            result = annotate_sentiment(result, word_column)
            result["sentiment_categories"] = result["sentiment_category_codes"].map(
                lambda codes: " / ".join(category_label(DLUT, item) for item in codes.split(" / "))
                if isinstance(codes, str) and codes else None
            )
    return result


def filter_frame(
    frame: pd.DataFrame,
    selected: Iterable[str],
    mode: str,
    category_filters: Mapping[str, Iterable[str]] | None = None,
) -> pd.DataFrame:
    keys = [key for key in dict.fromkeys(selected) if match_column(key) in frame.columns]
    if mode == FILTER_MODES[0] or not keys:
        return frame
    filters = category_filters or {}
    masks: list[pd.Series] = []
    for key in keys:
        mask = frame[match_column(key)].fillna(False).astype(bool)
        wanted = {str(value) for value in filters.get(key, ()) if str(value)}
        if wanted:
            codes = frame[code_column(key)].fillna("").astype(str)
            mask &= codes.apply(
                lambda value: bool(wanted.intersection(part.strip() for part in value.split(" / ")))
            )
        masks.append(mask)
    combined = pd.concat(masks, axis=1)
    keep = combined.any(axis=1) if mode == FILTER_MODES[1] else combined.all(axis=1)
    return frame[keep].copy()


def matched_by_any(frame: pd.DataFrame, selected: Iterable[str]) -> pd.Series:
    columns = [match_column(key) for key in selected if match_column(key) in frame.columns]
    if not columns:
        return pd.Series(False, index=frame.index, dtype=bool)
    return frame[columns].fillna(False).astype(bool).any(axis=1)


def display_columns(selected: Iterable[str]) -> dict[str, str]:
    keys = set(selected)
    columns: dict[str, str] = {}
    if DLUT in keys:
        columns.update({
            "sentiment_matched": "DLUT match",
            "sentiment_categories": "Emotion categories",
            "sentiment_strength": "Highest intensity",
            "sentiment_polarities": "Polarity codes",
            "sentiment_pos": "Part of speech",
            "sentiment_senses": "Listed senses",
        })
    return columns


def present_frame(frame: pd.DataFrame, selected: Iterable[str]) -> pd.DataFrame:
    rename = display_columns(selected)
    annotation = set(all_annotation_columns())
    keep_annotation = set(rename)
    drop = [column for column in frame.columns if column in annotation and column not in keep_annotation]
    return frame.drop(columns=drop, errors="ignore").rename(columns=rename)


def method_note(selected: Iterable[str], mode: str) -> str:
    keys = list(selected)
    if not keys:
        return "No research lexicon applied."
    names = ", ".join(label(key) for key in keys)
    return (
        f"Complete tokens are matched against {names}. "
        f"The selected lexicon filter is {mode.lower()}."
    )
