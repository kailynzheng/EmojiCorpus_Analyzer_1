from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from utils.database import active_corpus, query_df, query_one
from utils.ui import method_note, page_header, require_database, show_platform_forms
from utils.ui_labels import TEXT_ROLES, collection_label, domain_label


page_header("Corpus Overview", "Counts and discussion roles for the selected corpus.")
if not require_database():
    st.stop()


@st.cache_data(ttl=600, show_spinner=False)
def load_overview(version: str):
    counts = dict(query_df("""
        SELECT 'posts' item, count(*) n FROM core.posts
        UNION ALL SELECT 'comments', count(*) FROM core.comments WHERE text_type='comment'
        UNION ALL SELECT 'replies', count(*) FROM core.comments WHERE text_type='reply'
    """).itertuples(index=False, name=None))
    emoji = query_df("""
        SELECT et.emoji_class,
               count(DISTINCT et.emoji_id) AS type_count,
               count(*) AS token_count,
               count(DISTINCT eo.text_id) AS text_count
        FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
        WHERE et.is_formal
        GROUP BY et.emoji_class
    """)
    domains = query_df("""
        SELECT d.domain_name, count(*) n
        FROM ling.post_domains pd JOIN ling.source_domains d USING(domain_id)
        WHERE d.domain_name <> '未提供'
        GROUP BY d.domain_name ORDER BY n DESC LIMIT 15
    """)
    missing_domain = query_one("""
        SELECT count(*) FROM ling.post_domains pd
        JOIN ling.source_domains d USING(domain_id)
        WHERE d.domain_name='未提供'
    """)[0]
    return counts, emoji, domains, missing_domain


corpus = active_corpus()
st.text(corpus.name)
if corpus.synthetic:
    st.caption("Synthetic demo · constructed texts and invented labels")
if corpus.is_rednote_export:
    st.caption("RedNote export · [textR] platform form rule")
counts, emoji, domains, missing_domain = load_overview(corpus.key)
posts = counts.get("posts", 0)
comments = counts.get("comments", 0)
replies = counts.get("replies", 0)
total = posts + comments + replies

cols = st.columns(4)
cols[0].metric("Corpus texts", f"{total:,}")
cols[1].metric("Notes" if corpus.is_rednote_export else "Original posts", f"{posts:,}")
cols[2].metric("First-level comments", f"{comments:,}")
cols[3].metric("Nested replies", f"{replies:,}")

st.subheader("Emoji inventory")
emoji_lookup = {row.emoji_class: row for row in emoji.itertuples()}
inventory = []
for key, label in [(corpus.native_class, corpus.native_label), ("unicode", "Unicode rule matches")]:
    row = emoji_lookup.get(key)
    inventory.append({
        "Emoji class": label,
        "Distinct forms": f"{int(row.type_count) if row else 0:,}",
        "Occurrences": f"{int(row.token_count) if row else 0:,}",
        "Texts containing the class": f"{int(row.text_count) if row else 0:,}",
    })
st.dataframe(pd.DataFrame(inventory), hide_index=True, width="stretch")
native_forms = query_df("""
    SELECT et.raw_form FROM ling.emoji_occurrences eo
    JOIN ling.emoji_types et USING(emoji_id)
    WHERE et.is_formal AND et.emoji_class=?
    GROUP BY et.raw_form ORDER BY count(*) DESC, et.raw_form LIMIT 12
""", [corpus.native_class])
show_platform_forms(native_forms["raw_form"].tolist(), limit=12)
both = query_one("""
    SELECT count(*) FROM (
        SELECT o.text_id FROM ling.emoji_occurrences o JOIN ling.emoji_types e USING (emoji_id)
        WHERE e.is_formal AND e.emoji_class IN ('unicode', ?)
        GROUP BY o.text_id HAVING count(DISTINCT e.emoji_class)=2
    )
""", [corpus.native_class])[0]
st.caption(f"{both:,} texts contain both classes.")

left, right = st.columns(2)
with left:
    st.subheader("Texts by discussion role")
    type_frame = query_df("SELECT text_type, count(*) n FROM analysis.corpus_texts GROUP BY text_type")
    type_frame["Text role"] = type_frame["text_type"].map(TEXT_ROLES)
    fig = px.pie(
        type_frame, names="Text role", values="n", hole=.62, color="Text role",
        labels={"n": "Texts"}, color_discrete_sequence=["#D96B20", "#C49A35", "#756B5F"],
    )
    fig.update_layout(
        margin=dict(l=10, r=10, t=10, b=10),
        legend=dict(orientation="h", y=-0.08, title_text=""),
    )
    st.plotly_chart(fig, width="stretch")
with right:
    st.subheader(corpus.group_label)
    groups = collection_label if corpus.is_rednote_export else domain_label
    domains = domains.assign(domain=domains["domain_name"].map(groups))
    fig = px.bar(domains.sort_values("n"), x="n", y="domain", orientation="h", labels={"n": "Original posts", "domain": corpus.group_label}, color_discrete_sequence=["#D96B20"])
    fig.update_layout(margin=dict(l=10, r=10, t=10, b=10))
    fig.update_yaxes(automargin=True)
    st.plotly_chart(fig, width="stretch")
    st.caption(f"{missing_domain:,} original posts have no recorded label.")

if corpus.import_audit:
    audit_labels = {
        "notes_read": "Note records read",
        "comments_read": "Comment records read",
        "blank_notes": "Blank notes outside the text index",
        "blank_comments": "Blank comments outside the text index",
        "identical_note_fields": "Notes with identical title and description indexed once",
    }
    with st.expander("Import audit"):
        st.dataframe(pd.DataFrame([
            {"Measure": audit_labels.get(label, label), "Count": count}
            for label, count in corpus.import_audit
        ]), hide_index=True, width="stretch")
        st.caption("Collection labels are copied from the recorded collection queries.")
method_note(f"Index {corpus.version[:16]}. A post with multiple labels counts once under each label.")

