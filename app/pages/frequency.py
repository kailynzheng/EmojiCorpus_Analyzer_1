from __future__ import annotations

import plotly.express as px
import streamlit as st

from utils.database import active_corpus, query_df, query_one
from utils.ui import method_note, page_header, require_database, show_platform_forms
from utils.ui_labels import TEXT_ROLES


page_header("Emoji Frequency", "Compare occurrences, text coverage, and rates across emoji forms.")
if not require_database():
    st.stop()

scope_key = "public"
types = st.multiselect(
    "Text roles", list(TEXT_ROLES), default=list(TEXT_ROLES),
    format_func=TEXT_ROLES.__getitem__, key=f"wec_frequency_types_{scope_key}",
)
top_n = st.slider("Forms to plot", 10, 100, 30, 10, key=f"wec_frequency_top_n_{scope_key}")


@st.cache_data(ttl=600, show_spinner=False)
def frequency_data(version: str, emoji_class: str, text_types: tuple[str, ...]):
    denominator = query_one(
        "SELECT count(*) FROM analysis.corpus_texts t WHERE text_type IN (SELECT UNNEST(?::VARCHAR[]))",
        [list(text_types)],
    )[0]
    frame = query_df("""
        WITH selected AS (
          SELECT text_id FROM analysis.corpus_texts t
          WHERE text_type IN (SELECT UNNEST(?::VARCHAR[]))
          
        ), counts AS (
          SELECT et.raw_form,
                 count(*) actual_count,
                 count(DISTINCT eo.text_id) text_frequency
          FROM ling.emoji_occurrences eo
          JOIN ling.emoji_types et USING(emoji_id)
          JOIN selected s USING(text_id)
          WHERE et.is_formal AND et.emoji_class=?
          GROUP BY et.raw_form
        )
        SELECT raw_form, actual_count, text_frequency,
               round(text_frequency * 100.0 / ?, 5) text_use_rate,
               round(actual_count * 100.0 / sum(actual_count) OVER (), 5) emoji_share,
               round(actual_count * 10000.0 / ?, 5) standardized_per_10k
        FROM counts ORDER BY actual_count DESC, raw_form
    """, [list(text_types), emoji_class, denominator, denominator])
    return denominator, frame


corpus = active_corpus()
unicode_tab, native_tab = st.tabs(["Unicode emoji", corpus.native_label])
for tab, emoji_class in [(unicode_tab, "unicode"), (native_tab, corpus.native_class)]:
    with tab:
        denominator, frame = frequency_data(corpus.key, emoji_class, tuple(types))
        if frame.empty:
            st.info("No emoji of this class were found in the selected text roles.")
            continue
        if emoji_class == corpus.native_class:
            show_platform_forms(frame["raw_form"].head(top_n).tolist())
        chart = frame.head(top_n).sort_values("actual_count")
        fig = px.bar(chart, x="actual_count", y="raw_form", orientation="h", labels={"actual_count": "Occurrences", "raw_form": "Emoji"}, color_discrete_sequence=["#D96B20"])
        fig.update_layout(height=max(420, len(chart) * 24), margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, width="stretch")
        st.dataframe(
            frame.rename(columns={
                "raw_form": "Emoji", "actual_count": "Occurrences", "text_frequency": "Texts with form",
                "text_use_rate": "Text coverage (%)", "emoji_share": "Share of class (%)",
                "standardized_per_10k": "Occurrences per 10,000 texts",
            }),
            hide_index=True,
            width="stretch",
        )
        method_note(
            f"Text coverage and occurrences per 10,000 are based on {denominator:,} selected texts. "
            "Every occurrence counts, including repeats in one text. Share of class uses occurrences in the current tab."
        )

