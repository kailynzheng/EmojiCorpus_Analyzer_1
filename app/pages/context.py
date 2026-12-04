from __future__ import annotations

import json
from collections import defaultdict
from html import escape

import pandas as pd
import streamlit as st

from utils.database import active_corpus, emoji_image_paths, query_df
from utils.emoji_parser import render_platform_html
from utils.ui import method_note, page_header, require_database
from utils.ui_labels import TEXT_ROLES


page_header("Thread Context", "Read the original post, comments, and replies captured in the corpus.")
if not require_database():
    st.stop()


if st.button("Back to Concordance"):
    st.switch_page("pages/search.py")

selected_wec_id = st.session_state.get("context_wec_id")
if not selected_wec_id:
    st.info("Open a result from Concordance to view its recorded discussion.")
    st.stop()

selected_frame = query_df("SELECT * FROM analysis.corpus_texts WHERE wec_id=?", [selected_wec_id])
if selected_frame.empty:
    st.warning("This record could not be found. Run the search again for the current corpus.")
    st.stop()

selected = selected_frame.iloc[0]
image_paths = emoji_image_paths()
current_anchor_id = f"wec-current-{int(selected.text_id)}"


def render_record(row, *, selected_record: bool = False, depth: int = 0, parent_id: str = "") -> None:
    target = st.container()
    if depth:
        indentation = 0.06 * min(depth, 4)
        _, target = st.columns([indentation, 1 - indentation])
    with target:
        with st.container(border=True):
            if selected_record:
                st.markdown(
                    f'<span id="{current_anchor_id}" class="wec-current-anchor" aria-hidden="true"></span>',
                    unsafe_allow_html=True,
                )
                st.markdown("<span class='wec-current-marker'>Selected match</span>", unsafe_allow_html=True)
            label = TEXT_ROLES.get(row.text_type, row.text_type)
            relation = f" · Reply to {escape(parent_id)}" if parent_id else ""
            if getattr(row, "relation_status", "") == "missing_parent":
                relation = " · Parent comment unavailable"
            st.markdown(
                f"**{escape(str(row.wec_id))} · {label}**　<span class='wec-meta'>{relation}</span>",
                unsafe_allow_html=True,
            )
            css_class = "wec-social-reply wec-text" if row.text_type == "reply" else "wec-social-text wec-text"
            st.markdown(
                f'<div class="{css_class}">{render_platform_html(row.content_display, image_paths)}</div>',
                unsafe_allow_html=True,
            )


if active_corpus().is_rednote_export:
    with st.expander("Source fields for the selected text"):
        fields = query_df("""
            SELECT input_role AS "Input", source_record AS "Record", field_name AS "Field",
                   char_start AS "Start", char_end AS "End"
            FROM ling.source_fields WHERE text_id=? ORDER BY char_start, field_name
        """, [int(selected.text_id)])
        st.dataframe(fields, hide_index=True, width="stretch")
        st.caption("Offsets are zero-based character positions in the displayed text. End is exclusive.")

if pd.isna(selected.post_key):
    st.warning("The original post is unavailable for this record.")
    render_record(selected, selected_record=True)
    method_note("Thread links are displayed when they are present in the corpus.")
    st.stop()

post = query_df(
    "SELECT * FROM analysis.corpus_texts WHERE post_key=? AND text_type='post'",
    [int(selected.post_key)],
)
st.subheader("Original post")
if post.empty:
    st.warning("The original post is unavailable in this snapshot.")
else:
    render_record(post.iloc[0], selected_record=selected.text_type == "post")

comments = query_df(
    "SELECT * FROM analysis.corpus_texts WHERE post_key=? AND text_type IN ('comment','reply') "
    "ORDER BY thread_order,comment_key",
    [int(selected.post_key)],
)
items = list(comments.itertuples(index=False))
keys = {int(row.comment_key) for row in items if pd.notna(row.comment_key)}
direct, orphan_replies = [], []
replies_by_parent = defaultdict(list)
for row in items:
    if row.text_type == "comment":
        direct.append(row)
    elif (
        pd.notna(row.parent_comment_key)
        and int(row.parent_comment_key) in keys
        and row.parent_comment_key != row.comment_key
    ):
        replies_by_parent[int(row.parent_comment_key)].append(row)
    else:
        orphan_replies.append(row)

seen = set()


def render_branches(roots) -> None:
    stack = [(row, 0, "") for row in reversed(roots)]
    while stack:
        row, depth, parent_id = stack.pop()
        if row.text_id in seen:
            continue
        seen.add(row.text_id)
        render_record(row, selected_record=row.wec_id == selected_wec_id, depth=depth, parent_id=parent_id)
        if pd.notna(row.comment_key):
            stack.extend(
                (child, depth + 1, str(row.wec_id))
                for child in reversed(replies_by_parent[int(row.comment_key)])
            )

st.subheader("Captured comments and replies")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Total comments and replies", f"{len(comments):,}")
m2.metric("First-level comments", f"{len(direct):,}")
m3.metric("Nested replies", f"{len(items) - len(direct):,}")
m4.metric("Replies without a parent", f"{len(orphan_replies):,}")
st.caption("Replies follow their recorded parents, including replies to other replies.")

if comments.empty:
    st.info("The corpus contains no comments for this post.")
else:
    render_branches(direct)
    if orphan_replies:
        st.markdown("#### Replies with unavailable parents")
        render_branches(orphan_replies)
    remaining = [row for row in items if row.text_id not in seen]
    if remaining:
        st.markdown("#### Replies in cyclic chains")
        st.caption("Each record in these chains is shown once.")
        render_branches(remaining)

method_note(
    "This view shows all first-level comments and nested replies linked to the post in this snapshot. "
    "The corpus uses local discussion identifiers."
)

# Only auto-locate after a fresh click from the search results. Keeping the
# selected record in session state still allows ordinary reruns on this page
# without repeatedly pulling the reader away from the top.
if st.session_state.get("context_scroll_wec_id") == selected_wec_id:
    st.session_state.pop("context_scroll_wec_id", None)
    anchor_json = json.dumps(current_anchor_id)
    st.html(
        f"""
        <script>
        (() => {{
          const anchorId = {anchor_json};
          let attempts = 0;
          const locate = () => {{
            const target = document.getElementById(anchorId);
            if (target) {{
              target.scrollIntoView({{ behavior: "smooth", block: "center" }});
              return;
            }}
            attempts += 1;
            if (attempts < 30) window.setTimeout(locate, 100);
          }};
          window.setTimeout(locate, 120);
        }})();
        </script>
        """,
        unsafe_allow_javascript=True,
    )
