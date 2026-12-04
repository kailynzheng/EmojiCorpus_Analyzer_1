from __future__ import annotations

import plotly.express as px
import pandas as pd
import streamlit as st

from utils.database import active_corpus, emoji_image_paths, query_df, query_one
from utils.emoji_parser import render_platform_html
from utils.ui import method_note, page_header, require_database
from utils.ui_labels import PUNCTUATION_POSITIONS, SENTENCE_POSITIONS, SEQUENCE_PATTERNS, TEXT_ROLES


page_header("Emoji Structure", "Examine emoji placement, punctuation, and repetition.")
if not require_database():
    st.stop()

scope_key = "public"

corpus = active_corpus()
class_names = {"unicode": "Unicode emoji", corpus.native_class: corpus.native_label}
emoji_class = st.radio("Emoji class", list(class_names), format_func=class_names.__getitem__, horizontal=True,
                       key=f"wec_structure_class_{scope_key}")
class_label = class_names[emoji_class]


@st.cache_data(ttl=600, show_spinner=False)
def emoji_options(version: str, cls: str):
    subject_condition = ""
    return query_df("""
        SELECT et.raw_form,count(*) occurrence_count
        FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
        JOIN analysis.corpus_texts t USING(text_id)
        WHERE et.is_formal AND et.emoji_class=?
        """ + subject_condition + """
        GROUP BY et.raw_form ORDER BY occurrence_count DESC,et.raw_form
    """, [cls])


options = emoji_options(corpus.key, emoji_class)
all_label = f"All {class_label}"
selected_target = st.selectbox(
    "Emoji form",
    [all_label, *options["raw_form"].tolist()],
    key=f"wec_structure_target_{scope_key}_{emoji_class}",
    help="Type a Unicode form or a bracketed platform label to find it.",
)
emoji_form = None if selected_target == all_label else selected_target
if emoji_form and emoji_class == corpus.native_class:
    st.markdown(
        f'<div class="wec-text">{render_platform_html(emoji_form, emoji_image_paths())}</div>',
        unsafe_allow_html=True,
    )
types = st.multiselect(
    "Text roles", list(TEXT_ROLES), default=list(TEXT_ROLES),
    format_func=TEXT_ROLES.__getitem__, key=f"wec_structure_types_{scope_key}",
)


@st.cache_data(ttl=600, show_spinner=False)
def structure_data(version: str, cls: str, text_types: tuple[str, ...], raw_form: str | None, native_class: str):
    subject_condition = ""
    form_condition = " AND et.raw_form=?" if raw_form else ""
    occurrence_params = [cls, list(text_types), *([raw_form] if raw_form else [])]
    common = """
      FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
      JOIN analysis.corpus_texts t USING(text_id)
      WHERE et.is_formal AND et.emoji_class=?
        AND t.text_type IN (SELECT UNNEST(?::VARCHAR[]))
    """ + form_condition + subject_condition
    sentence = query_df("SELECT eo.sentence_position category, count(*) n " + common + " GROUP BY 1", occurrence_params)
    punct = query_df("SELECT eo.punctuation_position category, count(*) n " + common + " GROUP BY 1", occurrence_params)
    companion = query_df("SELECT CASE WHEN eo.accompanied_text THEN 'With lexical text' ELSE 'Without lexical text' END category, count(*) n " + common + " GROUP BY 1", occurrence_params)
    if raw_form:
        sequences = query_df("""
          SELECT es.pattern category, count(*) n
          FROM ling.emoji_sequences es JOIN analysis.corpus_texts t USING(text_id)
          WHERE t.text_type IN (SELECT UNNEST(?::VARCHAR[]))
            """ + subject_condition + """
            AND EXISTS (
              SELECT 1 FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
              WHERE eo.sequence_id=es.sequence_id AND et.emoji_class=?
                AND et.raw_form=? AND et.is_formal
            )
          GROUP BY 1
        """, [list(text_types), cls, raw_form])
        cross_type = query_one("""
          SELECT count(*) FROM ling.emoji_sequences es JOIN analysis.corpus_texts t USING(text_id)
          WHERE t.text_type IN (SELECT UNNEST(?::VARCHAR[]))
            """ + subject_condition + """
            AND EXISTS (
              SELECT 1 FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
              WHERE eo.sequence_id=es.sequence_id AND et.is_formal
                AND et.emoji_class=? AND et.raw_form=?
            )
            AND EXISTS (
              SELECT 1 FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
              WHERE eo.sequence_id=es.sequence_id AND et.is_formal AND et.emoji_class<>?
            )
        """, [list(text_types), cls, raw_form, cls])[0]
    else:
        sequences = query_df("""
          SELECT es.pattern category, count(*) n
          FROM ling.emoji_sequences es JOIN analysis.corpus_texts t USING(text_id)
          WHERE t.text_type IN (SELECT UNNEST(?::VARCHAR[]))
            """ + subject_condition + """
            AND EXISTS (
              SELECT 1 FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
              WHERE eo.sequence_id=es.sequence_id AND et.emoji_class=? AND et.is_formal
            )
            AND NOT EXISTS (
              SELECT 1 FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
              WHERE eo.sequence_id=es.sequence_id AND et.is_formal AND et.emoji_class<>?
            )
          GROUP BY 1
        """, [list(text_types), cls, cls])
        cross_type = query_one("""
          SELECT count(*) FROM ling.emoji_sequences es JOIN analysis.corpus_texts t USING(text_id)
          WHERE t.text_type IN (SELECT UNNEST(?::VARCHAR[]))
            """ + subject_condition + """
            AND EXISTS (SELECT 1 FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id) WHERE eo.sequence_id=es.sequence_id AND et.is_formal AND et.emoji_class='unicode')
            AND EXISTS (SELECT 1 FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id) WHERE eo.sequence_id=es.sequence_id AND et.is_formal AND et.emoji_class=?)
        """, [list(text_types), native_class])[0]
    text_summary = query_df("""
      WITH per_form AS (
        SELECT eo.text_id,eo.emoji_id,count(*) n,count(DISTINCT eo.sequence_id) sequence_n
        FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
        JOIN analysis.corpus_texts t USING(text_id)
        WHERE et.is_formal AND et.emoji_class=?
          AND t.text_type IN (SELECT UNNEST(?::VARCHAR[]))
          """ + form_condition + subject_condition + """
        GROUP BY eo.text_id,eo.emoji_id
      ), per_text AS (
        SELECT text_id,sum(n) emoji_count,count(*) type_count,
               max(CASE WHEN n>1 THEN 1 ELSE 0 END) has_repeat,
               max(CASE WHEN n>1 AND sequence_n>1 THEN 1 ELSE 0 END) has_nonconsecutive
        FROM per_form GROUP BY text_id
      )
      SELECT count(*) text_count,avg(emoji_count) avg_emoji,
             avg(type_count) avg_types,sum(has_repeat) repeated_texts,
             sum(has_nonconsecutive) nonconsecutive_texts
      FROM per_text
    """, occurrence_params)
    return sentence, punct, companion, sequences, cross_type, text_summary


sentence, punct, companion, sequences, cross_type, text_summary = structure_data(corpus.key, emoji_class, tuple(types), emoji_form, corpus.native_class)
sentence["Category"] = sentence["category"].map(SENTENCE_POSITIONS)
punct["Category"] = punct["category"].map(PUNCTUATION_POSITIONS)
sequences["Category"] = sequences["category"].map(SEQUENCE_PATTERNS)

left, right = st.columns(2)
with left:
    st.subheader("Sentence position")
    st.plotly_chart(px.pie(sentence, names="Category", values="n", hole=.55, color_discrete_sequence=["#D96B20", "#C49A35", "#756B5F", "#E5B878"]), width="stretch")
with right:
    st.subheader("Punctuation adjacency")
    st.plotly_chart(px.bar(punct.sort_values("n"), x="n", y="Category", orientation="h", labels={"n": "Occurrences"}, color_discrete_sequence=["#D96B20"]), width="stretch")
left, right = st.columns(2)
with left:
    st.subheader("Accompanying text")
    st.plotly_chart(px.bar(companion, x="category", y="n", labels={"category": "", "n": "Occurrences"}, color_discrete_sequence=["#C49A35"]), width="stretch")
with right:
    st.subheader("Adjacent sequences")
    st.plotly_chart(px.bar(sequences, x="Category", y="n", labels={"Category": "", "n": "Sequences"}, color_discrete_sequence=["#D96B20"]), width="stretch")

st.subheader("Repetition by text")
summary = text_summary.iloc[0]
def safe_number(value: object) -> float:
    return 0.0 if pd.isna(value) else float(value)


m1, m2, m3, m4 = st.columns(4)
m1.metric("Texts with selected emoji", f"{int(safe_number(summary.text_count)):,}")
m2.metric("Occurrences per matching text", f"{safe_number(summary.avg_emoji):.3f}")
if emoji_form:
    m3.metric("Texts repeating the selected form", f"{int(safe_number(summary.repeated_texts)):,}")
else:
    m3.metric("Forms per matching text", f"{safe_number(summary.avg_types):.3f}")
m4.metric("Texts with nonconsecutive repeats", f"{int(safe_number(summary.nonconsecutive_texts)):,}")
cross_label = "Sequences shared with the other class" if emoji_form else "Mixed Unicode and platform sequences"
st.metric(cross_label, f"{int(cross_type):,}")

total_occurrences = int(sentence["n"].sum()) if not sentence.empty else 0
scope_name = emoji_form or class_label
sequence_note = "sequences containing the selected emoji" if emoji_form else f"sequences made up only of {class_label}"
method_note(
    f"Position summaries for {scope_name} are based on {total_occurrences:,} occurrences. "
    f"The sequence chart counts {sequence_note}. Mixed-class sequences also have a separate total. "
    "Text or punctuation between emoji starts a new sequence."
)

