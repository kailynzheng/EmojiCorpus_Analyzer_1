from __future__ import annotations

from collections import Counter

import plotly.express as px
import streamlit as st

from utils.analysis import collocations_from_token_rows, count_marginal_tokens
from utils.database import active_corpus, platform_forms, query_df, query_one
from utils.lexicon_registry import (
    FILTER_MODES,
    annotate_frame as annotate_lexicons,
    availability as lexicon_availability,
    categories as lexicon_categories,
    category_label as lexicon_category_label,
    filter_frame as filter_lexicons,
    label as lexicon_label,
    method_note as lexicon_method_note,
    present_frame as present_lexicons,
)
from utils.tokenization import PositionTokenizer
from utils.tokenization_store import (
    active_version,
    corpus_key,
    get_marginal_cache,
    put_marginal_cache,
    tokenize_rows_cached,
)
from utils.ui import method_note, page_header, require_database, show_platform_forms
from utils.ui_labels import TEXT_ROLES, collocation_table


page_header("Collocation", "Count units to the left and right of a selected emoji.")
if not require_database():
    st.stop()


@st.cache_data(ttl=600, show_spinner=False)
def emoji_options(version: str, cls: str):
    return query_df("""
        SELECT et.raw_form, count(*) n FROM ling.emoji_occurrences eo
        JOIN ling.emoji_types et USING(emoji_id)
        WHERE et.is_formal AND et.emoji_class=?
        GROUP BY et.raw_form ORDER BY n DESC, et.raw_form
    """, [cls])


@st.cache_data(ttl=3600, show_spinner="Counting corpus units with the active tokenizer…")
def marginal_stats(
    corpus_version: str,
    text_types: tuple[str, ...],
    token_mode: str,
    include_topics: bool,
    include_emoji_nodes: bool,
    apply_stopwords: bool,
    version_id: str,
    tokenizer_name: str,
    dictionary_text: str,
    stopwords_text: str,
    verified_platform: tuple[str, ...],
):
    parameters = {
        "text_types": list(text_types),
        "include_topics": include_topics,
        "include_emoji_nodes": include_emoji_nodes,
        "apply_stopwords": apply_stopwords,
    }
    stored = get_marginal_cache(version_id, token_mode, parameters)
    if stored is not None:
        return stored
    tokenizer = PositionTokenizer(tokenizer_name, dictionary_text, stopwords_text, verified_platform)
    blocked = tokenizer.stopwords if apply_stopwords else set()
    frame = query_df("""
        SELECT text_id,content_display FROM analysis.corpus_texts
        WHERE text_type IN (SELECT UNNEST(?::VARCHAR[]))
        ORDER BY text_id
    """, [list(text_types)])
    counts: Counter[tuple[str, str]] = Counter()
    total = 0
    for start in range(0, len(frame), 2000):
        batch = frame.iloc[start:start + 2000]
        rows = [(int(row.text_id), str(row.content_display or "")) for row in batch.itertuples(index=False)]
        token_rows = tokenize_rows_cached(
            tokenizer, version_id, rows, token_mode,
            include_topics=include_topics, persist=not include_topics,
        )
        batch_counts, batch_total = count_marginal_tokens(token_rows, blocked, include_emoji_nodes)
        counts.update(batch_counts)
        total += batch_total
    put_marginal_cache(version_id, token_mode, parameters, counts, total, len(frame))
    return dict(counts), total, len(frame)


source_key = corpus_key()
version = active_version()
version_id = str(version["version_id"])
tokenizer_name = str(version["tokenizer_name"])
dictionary_text = str(version["dictionary_text"] or "")
stopwords_text = str(version["stopwords_text"] or "")
verified_platform = platform_forms()
lexicon_state = lexicon_availability()
available_lexicons = [key for key, ready in lexicon_state.items() if ready]

st.caption(f"Active tokenizer `{version_id}` · {tokenizer_name}")
corpus = active_corpus()
class_names = {"unicode": "Unicode emoji", corpus.native_class: corpus.native_label}
emoji_class = st.radio("Target emoji class", list(class_names), format_func=class_names.__getitem__, horizontal=True)
options = emoji_options(source_key, emoji_class)
if options.empty:
    st.info("No emoji are available for analysis.")
    st.stop()

with st.form("collocation_form"):
    c1, c2, c3, c4 = st.columns(4)
    target = c1.selectbox("Target emoji", options["raw_form"].tolist())
    mode_label = c2.selectbox("Analysis unit", ["Word", "Character (grapheme)"])
    left_window = c3.slider("Left window", 1, 20, 5, 1)
    right_window = c4.slider("Right window", 1, 20, 5, 1)
    d1, d2, d3 = st.columns(3)
    min_cooccurrence = d1.number_input(
        "Minimum co-occurrences", min_value=1, max_value=1000, value=1 if corpus.synthetic else 5,
    )
    include_topics = d2.checkbox("Include topic text", value=False)
    selected_types = d3.multiselect(
        "Text roles", list(TEXT_ROLES), default=list(TEXT_ROLES),
        format_func=TEXT_ROLES.__getitem__,
    )
    e1, e2 = st.columns(2)
    apply_stopwords = e1.checkbox(
        f"Use stopword list ({len([line for line in stopwords_text.splitlines() if line.strip()])} entries)",
        value=True,
    )
    include_emoji_nodes = e2.checkbox("Include emoji as collocates", value=False)
    selected_lexicons = st.multiselect(
        "Research lexicons",
        available_lexicons,
        default=available_lexicons,
        format_func=lexicon_label,
        help="Lexicon entries are matched to complete tokens after segmentation.",
    )
    lexicon_filter_mode = st.selectbox(
        "Lexicon filter",
        FILTER_MODES,
        disabled=not selected_lexicons,
        help="When several lexicons are selected, choose whether a match in any or all is required.",
    )
    category_filters: dict[str, list[str]] = {}
    if selected_lexicons:
        lexicon_columns = st.columns(len(selected_lexicons))
        for column, lexicon_key in zip(lexicon_columns, selected_lexicons):
            category_filters[lexicon_key] = column.multiselect(
                f"{lexicon_label(lexicon_key)} categories",
                lexicon_categories(lexicon_key),
                format_func=lambda code, key=lexicon_key: lexicon_category_label(key, code),
                help="Optional. Category selections apply when a lexicon match is required.",
            )
    score_mode = st.selectbox(
        "Scoring",
        ["Window counts", "Association scores"],
        help="Count mode reports left and right frequencies. Association mode also reports MI, LogDice, and t-score.",
    )
    run = st.form_submit_button("Run collocation", type="primary", width="stretch")

if emoji_class == corpus.native_class:
    show_platform_forms([target], limit=1)

unit_note = f"{tokenizer_name} token positions" if mode_label.startswith("Word") else "grapheme positions"
method_note(
    f"The window spans {left_window} {unit_note} on the left and {right_window} on the right. "
    "Windows stay within sentences. Punctuation, stopwords, and excluded emoji still occupy positions."
)
saved = st.session_state.get("wec_collocation_result")
if run:
    if not selected_types:
        st.warning("Select at least one text role.")
        st.stop()
    text_types = tuple(selected_types)
    token_mode = "word" if mode_label.startswith("Word") else "character"
    tokenizer = PositionTokenizer(tokenizer_name, dictionary_text, stopwords_text, verified_platform)
    blocked = tokenizer.stopwords if apply_stopwords else set()
    association_used = score_mode.startswith("Association")

    spinner_text = (
        "Loading corpus frequencies and calculating association scores…"
        if association_used else "Counting collocates in the selected windows…"
    )
    with st.spinner(spinner_text):
        occurrences = query_df("""
            SELECT t.text_id,t.content_display,eo.char_start,eo.char_end
            FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
            JOIN analysis.corpus_texts t USING(text_id)
            WHERE et.raw_form=? AND et.emoji_class=?
              AND t.text_type IN (SELECT UNNEST(?::VARCHAR[]))
        """, [target, emoji_class, list(text_types)])
        unique_texts = occurrences[["text_id", "content_display"]].drop_duplicates("text_id")
        occurrence_tokens = tokenize_rows_cached(
            tokenizer, version_id,
            [(int(row.text_id), str(row.content_display or "")) for row in unique_texts.itertuples(index=False)],
            token_mode, include_topics=include_topics,
            # Interactive analysis should not block on a large cache write.
            persist=False,
        )
        text_count = int(query_one("""
            SELECT count(*) FROM analysis.corpus_texts
            WHERE text_type IN (SELECT UNNEST(?::VARCHAR[]))
        """, [list(text_types)])[0])
        if association_used:
            marginal, total_tokens, text_count = marginal_stats(
                source_key, text_types, token_mode, include_topics,
                include_emoji_nodes, apply_stopwords, version_id, tokenizer_name,
                dictionary_text, stopwords_text, verified_platform,
            )
        else:
            marginal, total_tokens = None, None
        frame = collocations_from_token_rows(
            occurrences, occurrence_tokens, left_window, right_window,
            marginal, total_tokens, blocked, include_emoji_nodes,
        )

    frame = annotate_lexicons(collocation_table(frame), "Collocate", selected_lexicons)
    frame = filter_lexicons(frame, selected_lexicons, lexicon_filter_mode, category_filters)
    saved = {
        "source_key": source_key,
        "version_id": version_id,
        "frame": frame,
        "target": target,
        "token_mode": token_mode,
        "occurrence_count": len(occurrences),
        "text_count": text_count,
        "total_tokens": total_tokens,
        "association_used": association_used,
        "apply_stopwords": apply_stopwords,
        "selected_lexicons": list(selected_lexicons),
        "lexicon_filter_mode": lexicon_filter_mode,
        "category_filters": category_filters,
        "min_cooccurrence": int(min_cooccurrence),
    }
    st.session_state.wec_collocation_result = saved
elif not saved or saved.get("source_key") != source_key or saved.get("version_id") != version_id:
    if not available_lexicons:
        st.caption("To add lexicon annotations, open Research lexicons under Tokenization.")
    st.stop()

frame = saved["frame"]
target = saved["target"]
token_mode = saved["token_mode"]
occurrence_count = int(saved["occurrence_count"])
text_count = int(saved["text_count"])
total_tokens = saved["total_tokens"]
association_used = bool(saved["association_used"])
result_stopwords = bool(saved["apply_stopwords"])
result_lexicons = list(saved.get("selected_lexicons", []))
result_lexicon_mode = str(saved.get("lexicon_filter_mode", FILTER_MODES[0]))
result_minimum = int(saved["min_cooccurrence"])

if frame.empty:
    st.info("No collocates were found for the selected settings.")
    st.stop()
sort_columns = ["Co-occurrences", "LogDice"] if association_used else ["Co-occurrences"]
frame = frame[frame["Co-occurrences"] >= result_minimum].sort_values(sort_columns, ascending=False)
if frame.empty:
    st.info("No collocates meet the minimum count.")
    st.stop()
metric_options = ["Co-occurrences", "MI", "LogDice", "t-score"] if association_used else ["Co-occurrences"]
metric = st.selectbox("Sort by", metric_options)
view = frame.sort_values(metric, ascending=False).head(50)
fig = px.bar(
    view.head(25).sort_values(metric), x=metric, y="Collocate", orientation="h",
    color="Category", color_discrete_map={"Word": "#D96B20", "Han character": "#D96B20", "Unicode emoji": "#C49A35", "Platform emoji": "#6E7E56"},
)
fig.update_layout(height=max(450, min(800, len(view.head(25)) * 26)), margin=dict(l=10, r=10, t=10, b=10))
st.plotly_chart(fig, width="stretch")
hidden_columns = ["Token type"]
if not association_used:
    hidden_columns.extend(["Corpus frequency", "MI", "LogDice", "t-score"])
display_view = present_lexicons(view.drop(columns=hidden_columns), result_lexicons)
st.dataframe(display_view, hide_index=True, width="stretch")
export_drop = [] if association_used else ["Corpus frequency", "MI", "LogDice", "t-score"]
export_frame = present_lexicons(frame.drop(columns=export_drop), result_lexicons)
st.download_button(
    "Download collocates (CSV)",
    export_frame.to_csv(index=False).encode("utf-8-sig"),
    file_name=f"eca_collocates_{token_mode}.csv",
    mime="text/csv",
)
stop_note = "Stopword filtering is on." if result_stopwords else "Stopword filtering is off."
research_lexicon_note = lexicon_method_note(result_lexicons, result_lexicon_mode)
association_note = (
    f"Association scores use {int(total_tokens):,} eligible corpus units before score-specific adjustments. "
    if association_used and total_tokens is not None
    else "Window counts mode reports observed co-occurrences. "
)
method_note(
    f"The index contains {occurrence_count:,} target occurrences in the selected scope of {text_count:,} texts. {association_note}"
    "Each occurrence of a collocate counts. "
    f"{stop_note} Counters keep the original window distances. {research_lexicon_note}"
)
