from __future__ import annotations

import plotly.express as px
import streamlit as st

from utils.database import active_corpus, query_df, query_one
from utils.ui import method_note, page_header, require_database, show_platform_forms
from utils.ui_labels import TEXT_ROLES, UNSPECIFIED_DOMAIN, collection_label, domain_label


page_header("Source Labels", "Compare emoji use across the source labels recorded for original posts.")
if not require_database():
    st.stop()


@st.cache_data(ttl=600, show_spinner=False)
def load_domains(version: str):
    return query_df("""
        SELECT d.domain_name,
               count(*) AS post_count,
               round(count(*) * 100.0 / (SELECT count(*) FROM core.posts), 3) AS post_rate
        FROM ling.post_domains pd JOIN ling.source_domains d USING(domain_id)
        GROUP BY d.domain_name ORDER BY post_count DESC, d.domain_name
    """)


@st.cache_data(ttl=600, show_spinner=False)
def domain_emoji_data(version: str, domains: tuple[str, ...], include_related: bool, native_class: str):
    text_condition = "TRUE" if include_related else "t.text_type='post'"
    parameters = [list(domains)]
    summary = query_df(f"""
        WITH selected_posts AS (
          SELECT DISTINCT pd.post_key
          FROM ling.post_domains pd JOIN ling.source_domains d USING(domain_id)
          WHERE d.domain_name IN (SELECT UNNEST(?::VARCHAR[]))
        ), selected_texts AS (
          SELECT t.text_id,t.text_type
          FROM analysis.corpus_texts t JOIN selected_posts sp USING(post_key)
          WHERE {text_condition}
        )
        SELECT
          (SELECT count(*) FROM selected_posts) domain_posts,
          (SELECT count(*) FROM selected_texts) selected_texts,
          count(DISTINCT CASE WHEN et.is_formal THEN eo.text_id END) emoji_texts,
          count(CASE WHEN et.is_formal AND et.emoji_class='unicode' THEN 1 END) unicode_tokens,
          count(DISTINCT CASE WHEN et.is_formal AND et.emoji_class='unicode' THEN et.emoji_id END) unicode_types,
          count(CASE WHEN et.is_formal AND et.emoji_class=? THEN 1 END) native_tokens,
          count(DISTINCT CASE WHEN et.is_formal AND et.emoji_class=? THEN et.emoji_id END) native_types
        FROM selected_texts st
        LEFT JOIN ling.emoji_occurrences eo USING(text_id)
        LEFT JOIN ling.emoji_types et USING(emoji_id)
    """, [*parameters, native_class, native_class])
    frequency = query_df(f"""
        WITH selected_posts AS (
          SELECT DISTINCT pd.post_key
          FROM ling.post_domains pd JOIN ling.source_domains d USING(domain_id)
          WHERE d.domain_name IN (SELECT UNNEST(?::VARCHAR[]))
        ), selected_texts AS (
          SELECT t.text_id
          FROM analysis.corpus_texts t JOIN selected_posts sp USING(post_key)
          WHERE {text_condition}
        ), denominator AS (
          SELECT count(*) n FROM selected_texts
        )
        SELECT et.emoji_class,et.raw_form,
               count(*) actual_count,
               count(DISTINCT eo.text_id) text_frequency,
               round(count(*) * 10000.0 / nullif((SELECT n FROM denominator),0), 3) standardized_per_10k
        FROM selected_texts st
        JOIN ling.emoji_occurrences eo USING(text_id)
        JOIN ling.emoji_types et USING(emoji_id)
        WHERE et.is_formal
        GROUP BY et.emoji_class,et.raw_form
        ORDER BY actual_count DESC,et.raw_form
    """, parameters)
    text_types = query_df(f"""
        WITH selected_posts AS (
          SELECT DISTINCT pd.post_key
          FROM ling.post_domains pd JOIN ling.source_domains d USING(domain_id)
          WHERE d.domain_name IN (SELECT UNNEST(?::VARCHAR[]))
        )
        SELECT t.text_type,count(*) n
        FROM analysis.corpus_texts t JOIN selected_posts sp USING(post_key)
        WHERE {text_condition}
        GROUP BY t.text_type
    """, parameters)
    return summary, frequency, text_types


corpus = active_corpus()
display_label = collection_label if corpus.is_rednote_export else domain_label
label_basis = (
    "Collection labels describe the recorded collection query."
    if corpus.is_rednote_export else "Source domains use the labels supplied with the imported records."
)
st.caption(label_basis)
frame = load_domains(corpus.key)
total_posts = query_one("SELECT count(*) FROM core.posts")[0]
missing_row = frame[frame["domain_name"] == UNSPECIFIED_DOMAIN]
missing_count = int(missing_row.iloc[0].post_count) if not missing_row.empty else 0
chart_frame = frame[frame["domain_name"] != UNSPECIFIED_DOMAIN].copy()
chart_frame["domain"] = chart_frame["domain_name"].map(display_label)

st.subheader(corpus.group_label)
fig = px.bar(
    chart_frame.head(40).sort_values("post_count"),
    x="post_count",
    y="domain",
    orientation="h",
    labels={"post_count": "Original posts", "domain": corpus.group_label},
    color_discrete_sequence=["#D96B20"],
)
fig.update_layout(height=max(420, min(1000, len(chart_frame.head(40)) * 25)), margin=dict(l=10, r=10, t=10, b=10))
st.plotly_chart(fig, width="stretch")
st.caption(f"{missing_count:,} original posts have no recorded label.")

st.subheader("Emoji under selected labels")
selected = st.multiselect(
    corpus.group_label,
    frame["domain_name"].tolist(),
    format_func=display_label,
    help="The selection includes any chosen label and counts each original post once.",
)
scope_label = st.radio("Text scope", ["Original posts only", "Posts and linked comments and replies"], horizontal=True)
if not selected:
    st.info("Choose at least one label to see its Unicode and platform emoji statistics.")
    method_note(f"The overview covers {total_posts:,} original posts. Multiple labels can apply to one post.")
    st.stop()

include_related = scope_label == "Posts and linked comments and replies"
summary_frame, frequency, text_types = domain_emoji_data(corpus.key, tuple(selected), include_related, corpus.native_class)
summary = summary_frame.iloc[0]

m1, m2, m3, m4 = st.columns(4)
m1.metric("Original posts", f"{int(summary.domain_posts):,}")
m2.metric("Texts in scope", f"{int(summary.selected_texts):,}")
m3.metric("Texts with emoji", f"{int(summary.emoji_texts):,}")
use_rate = (float(summary.emoji_texts) / float(summary.selected_texts) * 100) if summary.selected_texts else 0.0
m4.metric("Text coverage", f"{use_rate:.2f}%")

u1, u2, w1, w2 = st.columns(4)
u1.metric("Unicode occurrences", f"{int(summary.unicode_tokens):,}")
u2.metric("Unicode forms", f"{int(summary.unicode_types):,}")
w1.metric(f"{corpus.platform} occurrences", f"{int(summary.native_tokens):,}")
w2.metric(f"{corpus.platform} forms", f"{int(summary.native_types):,}")

if include_related and not text_types.empty:
    text_types["Text role"] = text_types["text_type"].map(TEXT_ROLES)
    type_fig = px.bar(text_types, x="Text role", y="n", labels={"n": "Texts"}, color_discrete_sequence=["#C49A35"])
    type_fig.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10))
    st.plotly_chart(type_fig, width="stretch")

unicode_tab, native_tab = st.tabs(["Unicode emoji", corpus.native_label])
for tab, emoji_class in [(unicode_tab, "unicode"), (native_tab, corpus.native_class)]:
    with tab:
        current = frequency[frequency["emoji_class"] == emoji_class].copy()
        if current.empty:
            st.info("No emoji of this class were found under the selected labels and text scope.")
            continue
        if emoji_class == corpus.native_class:
            show_platform_forms(current["raw_form"].head(30).tolist())
        top = current.head(30).sort_values("actual_count")
        emoji_fig = px.bar(
            top,
            x="actual_count",
            y="raw_form",
            orientation="h",
            labels={"actual_count": "Occurrences", "raw_form": "Emoji"},
            color_discrete_sequence=["#D96B20"],
        )
        emoji_fig.update_layout(height=max(440, len(top) * 23), margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(emoji_fig, width="stretch")
        st.dataframe(
            current.head(100).rename(columns={
                "raw_form": "Emoji",
                "actual_count": "Occurrences",
                "text_frequency": "Texts with form",
                "standardized_per_10k": "Occurrences per 10,000 texts",
            })[["Emoji", "Occurrences", "Texts with form", "Occurrences per 10,000 texts"]],
            hide_index=True,
            width="stretch",
        )

selected_text = ", ".join(map(display_label, selected))
method_note(
    f"The selection covers {int(summary.selected_texts):,} texts for {selected_text}. Scope is {scope_label}. "
    "Selected labels are combined with OR and original posts are deduplicated. Every occurrence counts."
)
