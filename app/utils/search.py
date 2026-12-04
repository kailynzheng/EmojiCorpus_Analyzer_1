"""Composable, parameterized corpus search SQL."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SearchFilters:
    keyword: str = ""
    keyword_mode: str = "contains"
    text_types: list[str] = field(default_factory=lambda: ["post", "comment", "reply"])
    emoji_channels: list[str] = field(default_factory=list)
    emoji_channel_mode: str = "any"
    native_class: str = "platform"
    emoji_forms: list[str] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)
    topic: str = ""
    topic_scope: str = "current"
    sentence_positions: list[str] = field(default_factory=list)
    punctuation_positions: list[str] = field(default_factory=list)
    accompanied: str = "all"
    sequence_patterns: list[str] = field(default_factory=list)


def build_search_query(filters: SearchFilters, limit: int, offset: int, count: bool = False) -> tuple[str, list[Any]]:
    select = "COUNT(*)" if count else "t.*"
    sql = [f"SELECT {select} FROM analysis.corpus_texts t WHERE TRUE"]
    params: list[Any] = []
    if filters.text_types:
        sql.append("AND t.text_type IN (SELECT UNNEST(?::VARCHAR[]))")
        params.append(filters.text_types)
    if filters.keyword:
        if filters.keyword_mode == "regex":
            sql.append("AND regexp_matches(t.content_display, ?)")
            params.append(filters.keyword)
        elif filters.keyword_mode == "exact":
            sql.append("AND strpos(t.content_display, ?) > 0")
            params.append(filters.keyword)
        else:
            sql.append("AND contains(lower(t.content_display), lower(?))")
            params.append(filters.keyword)
    if filters.domains:
        sql.append("AND EXISTS (SELECT 1 FROM ling.post_domains pd JOIN ling.source_domains d USING(domain_id) WHERE pd.post_key=t.post_key AND d.domain_name IN (SELECT UNNEST(?::VARCHAR[])))")
        params.append(filters.domains)
    if filters.topic:
        if filters.topic_scope == "post":
            sql.append("AND EXISTS (SELECT 1 FROM ling.text_topics tt JOIN ling.topics tp USING(topic_id) JOIN core.posts p ON p.text_id=tt.text_id WHERE p.post_key=t.post_key AND contains(tp.topic_text, ?))")
        else:
            sql.append("AND EXISTS (SELECT 1 FROM ling.text_topics tt JOIN ling.topics tp USING(topic_id) WHERE tt.text_id=t.text_id AND contains(tp.topic_text, ?))")
        params.append(filters.topic)
    allow_candidates = "bracket_candidate" in filters.emoji_channels
    occurrence_conditions = ["eo.text_id=t.text_id"]
    if not allow_candidates:
        occurrence_conditions.append("et.is_formal")
    if filters.emoji_channels:
        occurrence_conditions.append("et.emoji_class IN (SELECT UNNEST(?::VARCHAR[]))")
        params.append(filters.emoji_channels)
    if filters.emoji_forms:
        occurrence_conditions.append("et.raw_form IN (SELECT UNNEST(?::VARCHAR[]))")
        params.append(filters.emoji_forms)
    if filters.sentence_positions:
        occurrence_conditions.append("eo.sentence_position IN (SELECT UNNEST(?::VARCHAR[]))")
        params.append(filters.sentence_positions)
    if filters.punctuation_positions:
        occurrence_conditions.append("eo.punctuation_position IN (SELECT UNNEST(?::VARCHAR[]))")
        params.append(filters.punctuation_positions)
    if filters.accompanied in {"yes", "no"}:
        occurrence_conditions.append("eo.accompanied_text=?")
        params.append(filters.accompanied == "yes")
    if len(occurrence_conditions) > 2 or filters.emoji_channels or filters.emoji_forms:
        sql.append("AND EXISTS (SELECT 1 FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id) WHERE " + " AND ".join(occurrence_conditions) + ")")
    class_constraints = {
        "unicode_only": (("unicode", True), (filters.native_class, False)),
        "platform_only": ((filters.native_class, True), ("unicode", False)),
        "both": (("unicode", True), (filters.native_class, True)),
    }
    for cls, present in class_constraints.get(filters.emoji_channel_mode, ()):
        predicate = "EXISTS" if present else "NOT EXISTS"
        sql.append(f"AND {predicate} (SELECT 1 FROM ling.emoji_occurrences eo "
                   "JOIN ling.emoji_types et USING(emoji_id) "
                   "WHERE eo.text_id=t.text_id AND et.is_formal AND et.emoji_class=?)")
        params.append(cls)
    if filters.sequence_patterns:
        sql.append("AND EXISTS (SELECT 1 FROM ling.emoji_sequences es WHERE es.text_id=t.text_id AND es.pattern IN (SELECT UNNEST(?::VARCHAR[])))")
        params.append(filters.sequence_patterns)
    if not count:
        sql.append("ORDER BY t.text_id")
        sql.append("LIMIT ? OFFSET ?")
        params.extend([limit, offset])
    return "\n".join(sql), params

