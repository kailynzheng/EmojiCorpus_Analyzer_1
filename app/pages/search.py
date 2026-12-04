from __future__ import annotations

import html

import streamlit as st

from utils.database import active_corpus, emoji_image_paths, query_df, query_one
from utils.emoji_parser import render_platform_markdown
from utils.search import SearchFilters, build_search_query
from utils.statistics import kwic_lines
from utils.ui import method_note, page_header, require_database
from utils.ui_labels import PUNCTUATION_POSITIONS, SENTENCE_POSITIONS, SEQUENCE_PATTERNS, TEXT_ROLES, collection_label, domain_label


page_header("Concordance", "Search text or emoji, then inspect each match in its recorded discussion.")
if not require_database():
    st.stop()


@st.cache_data(ttl=600, show_spinner=False)
def filter_options(version: str):
    domains = query_df("SELECT domain_name FROM ling.source_domains ORDER BY domain_name")["domain_name"].tolist()
    emoji = query_df("""
        SELECT raw_form, emoji_class FROM ling.emoji_types
        WHERE is_formal ORDER BY emoji_class, raw_form
    """)
    return domains, emoji


corpus = active_corpus()
domains, emoji_frame = filter_options(corpus.key)
type_labels = {label: role for role, label in TEXT_ROLES.items()}
position_labels = {label: key for key, label in SENTENCE_POSITIONS.items()}
punct_labels = {label: key for key, label in PUNCTUATION_POSITIONS.items()}
sequence_labels = {label: key for key, label in SEQUENCE_PATTERNS.items()}

persisted = st.session_state.get("wec_search_state", {})


def seed_state(key: str, default):
    if key not in st.session_state:
        st.session_state[key] = persisted.get(key, default)


def valid_multi(key: str, options: list[str], default: list[str]) -> list[str]:
    value = persisted.get(key, default)
    return [item for item in value if item in options]


seed_state("wec_search_keyword", "")
seed_state("wec_search_keyword_scope", persisted.get("wec_search_keyword_scope", "Text and emoji labels") if persisted.get("wec_search_keyword_scope") in ["Text and emoji labels", "Platform labels only", "Unicode emoji only", "Topics only"] else "Text and emoji labels")
seed_state("wec_search_keyword_mode", persisted.get("wec_search_keyword_mode", "Case-insensitive substring") if persisted.get("wec_search_keyword_mode") in ["Case-insensitive substring", "Case-sensitive substring", "Regular expression"] else "Case-insensitive substring")
seed_state("wec_search_text_types", valid_multi("wec_search_text_types", list(type_labels), list(type_labels)))
seed_state("wec_search_channel", persisted.get("wec_search_channel", "Any") if persisted.get("wec_search_channel") in ["Any", "Unicode emoji only", "Platform emoji only", "Both emoji classes", "Unverified bracket labels"] else "Any")
seed_state("wec_search_emoji", valid_multi("wec_search_emoji", emoji_frame["raw_form"].tolist(), []))
seed_state("wec_search_domains", valid_multi("wec_search_domains", domains, []))
seed_state("wec_search_topic_scope", persisted.get("wec_search_topic_scope", "Topics in this text") if persisted.get("wec_search_topic_scope") in ["Topics in this text", "Original post topics"] else "Topics in this text")
seed_state("wec_search_topic", "")
seed_state("wec_search_positions", valid_multi("wec_search_positions", list(position_labels), []))
seed_state("wec_search_punctuation", valid_multi("wec_search_punctuation", list(punct_labels), []))
seed_state("wec_search_accompanied", persisted.get("wec_search_accompanied", "Any") if persisted.get("wec_search_accompanied") in ["Any", "With lexical text", "Without lexical text"] else "Any")
seed_state("wec_search_sequences", valid_multi("wec_search_sequences", list(sequence_labels), []))
seed_state("wec_search_result_mode", persisted.get("wec_search_result_mode", "KWIC") if persisted.get("wec_search_result_mode") in ["KWIC", "Full text"] else "KWIC")
seed_state("wec_search_page_size", persisted.get("wec_search_page_size", 50) if persisted.get("wec_search_page_size") in [20, 50, 100] else 50)
seed_state("wec_search_kwic_window", int(persisted.get("wec_search_kwic_window", 20)))
seed_state("wec_search_page_number", int(persisted.get("wec_search_page_number", 1)))

SEARCH_STATE_KEYS = [key for key in st.session_state if key.startswith("wec_search_") and key != "wec_search_state"]


def save_search_state() -> None:
    state = {key: st.session_state.get(key) for key in SEARCH_STATE_KEYS}
    state["search_active"] = st.session_state.get("search_active", False)
    st.session_state.wec_search_state = state

with st.form("search_form"):
    c1, c2, c3 = st.columns([2, 1, 1])
    keyword = c1.text_input("Keyword or emoji", placeholder="Text, [platform label], or Unicode emoji", key="wec_search_keyword")
    keyword_scope = c2.selectbox("Search in", ["Text and emoji labels", "Platform labels only", "Unicode emoji only", "Topics only"], key="wec_search_keyword_scope")
    keyword_mode_label = c3.selectbox("Match type", ["Case-insensitive substring", "Case-sensitive substring", "Regular expression"], key="wec_search_keyword_mode")
    a1, a2, a3 = st.columns(3)
    selected_types = a1.multiselect("Text roles", list(type_labels), key="wec_search_text_types")
    channel_mode_label = a2.selectbox("Emoji class", ["Any", "Unicode emoji only", "Platform emoji only", "Both emoji classes", "Unverified bracket labels"], key="wec_search_channel")
    selected_emoji = a3.multiselect("Emoji forms", emoji_frame["raw_form"].tolist(), placeholder="Select one or more", key="wec_search_emoji")
    b1, b2, b3 = st.columns(3)
    selected_domains = b1.multiselect(
        corpus.group_label, domains,
        format_func=collection_label if corpus.is_rednote_export else domain_label,
        placeholder="Any selected label", key="wec_search_domains",
    )
    topic_scope_label = b2.selectbox("Topic scope", ["Topics in this text", "Original post topics"], key="wec_search_topic_scope")
    topic = b3.text_input("Topic", placeholder="Omit the # signs", key="wec_search_topic")
    p1, p2, p3 = st.columns(3)
    selected_positions = p1.multiselect("Sentence position", list(position_labels), key="wec_search_positions")
    selected_punct = p2.multiselect("Punctuation adjacency", list(punct_labels), key="wec_search_punctuation")
    accompanied_label = p3.selectbox("Accompanying text", ["Any", "With lexical text", "Without lexical text"], key="wec_search_accompanied")
    r1, _ = st.columns([1, 2])
    selected_sequences = r1.multiselect("Sequence patterns", list(sequence_labels), key="wec_search_sequences")
    submitted = st.form_submit_button("Search corpus", type="primary", width="stretch")

if "search_active" not in st.session_state:
    st.session_state.search_active = False
if submitted:
    st.session_state.search_active = True
    st.session_state.search_page = 1
    st.session_state.wec_search_page_number = 1
    save_search_state()

if not st.session_state.search_active:
    method_note("Filters combine with AND. Multiple selections within one filter combine with OR. Use the bracketed label to find a platform emoji in the text.")
    st.stop()

keyword_mode = {"Case-insensitive substring": "contains", "Case-sensitive substring": "exact", "Regular expression": "regex"}[keyword_mode_label]
channel_mode_map = {"Any": "any", "Unicode emoji only": "unicode_only", "Platform emoji only": "platform_only", "Both emoji classes": "both", "Unverified bracket labels": "any"}
channels = []
if channel_mode_label == "Unicode emoji only": channels = ["unicode"]
elif channel_mode_label == "Platform emoji only": channels = [corpus.native_class]
elif channel_mode_label == "Both emoji classes": channels = ["unicode", corpus.native_class]
elif channel_mode_label == "Unverified bracket labels": channels = ["bracket_candidate"]

filters = SearchFilters(
    keyword=keyword if keyword_scope == "Text and emoji labels" else "",
    keyword_mode=keyword_mode,
    text_types=[type_labels[item] for item in selected_types],
    emoji_channels=channels,
    emoji_channel_mode=channel_mode_map[channel_mode_label],
    native_class=corpus.native_class,
    emoji_forms=selected_emoji,
    domains=selected_domains,
    topic=keyword if keyword_scope == "Topics only" else topic,
    topic_scope="post" if topic_scope_label == "Original post topics" else "current",
    sentence_positions=[position_labels[item] for item in selected_positions],
    punctuation_positions=[punct_labels[item] for item in selected_punct],
    accompanied={"Any": "all", "With lexical text": "yes", "Without lexical text": "no"}[accompanied_label],
    sequence_patterns=[sequence_labels[item] for item in selected_sequences],
)
if keyword_scope == "Platform labels only" and keyword:
    filters.emoji_channels = [corpus.native_class]
    filters.emoji_forms = emoji_frame[(emoji_frame.emoji_class == corpus.native_class) & emoji_frame.raw_form.str.contains(keyword, regex=False)]["raw_form"].tolist()
    if not filters.emoji_forms:
        filters.keyword = "__ECA_NO_MATCH_SENTINEL__"
        filters.keyword_mode = "exact"
if keyword_scope == "Unicode emoji only" and keyword:
    filters.emoji_channels = ["unicode"]
    filters.emoji_forms = emoji_frame[(emoji_frame.emoji_class == "unicode") & emoji_frame.raw_form.str.contains(keyword, regex=False)]["raw_form"].tolist()
    if not filters.emoji_forms:
        filters.keyword = "__ECA_NO_MATCH_SENTINEL__"
        filters.keyword_mode = "exact"

count_sql, count_params = build_search_query(filters, 1, 0, count=True)
total = int(query_one(count_sql, count_params)[0])

result_mode, page_size, kwic_window = st.columns([1.2, 1, 1])
mode = result_mode.radio("Display", ["KWIC", "Full text"], horizontal=True, key="wec_search_result_mode")
size = page_size.selectbox("Texts per page", [20, 50, 100], key="wec_search_page_size")
window = kwic_window.slider("KWIC characters per side", 5, 100, step=5, key="wec_search_kwic_window")
max_page = max(1, (total + size - 1) // size)
st.session_state.wec_search_page_number = min(max(1, int(st.session_state.wec_search_page_number)), max_page)
page = st.number_input("Page", min_value=1, max_value=max_page, step=1, key="wec_search_page_number")
st.session_state.search_page = page
save_search_state()

result_sql, result_params = build_search_query(filters, size, (page - 1) * size)
results = query_df(result_sql, result_params)
st.markdown(f"**Matching texts** {total:,}  ·  Page {page:,} of {max_page:,}")

image_paths = emoji_image_paths()
matched_name_forms = filters.emoji_forms if keyword_scope in {"Platform labels only", "Unicode emoji only"} else []
target = keyword if keyword_scope == "Text and emoji labels" and keyword_mode != "regex" else (selected_emoji[0] if selected_emoji else (matched_name_forms[0] if matched_name_forms else ""))
if mode == "KWIC" and not target:
    st.info("Enter a keyword or select an emoji to show a KWIC line. The current results are shown as full text.")
    mode = "Full text"

for row in results.itertuples():
    if mode == "KWIC":
        row_target = next((form for form in matched_name_forms if form in row.content_display), target)
        lines = kwic_lines(row.content_display, row_target, window)
        with st.container(border=True, key=f"wec-result-{row.text_id}"):
            visible_lines = lines or [("", row.content_display, "")]
            for line_index, (left, node, right) in enumerate(visible_lines):
                label = (
                    f"{render_platform_markdown(left, image_paths)} "
                    f"**{render_platform_markdown(node, image_paths)}** "
                    f"{render_platform_markdown(right, image_paths)}"
                )
                if st.button(label, key=f"context-{row.text_id}-{line_index}", help="Open the recorded discussion", width="stretch"):
                    save_search_state()
                    st.session_state.context_wec_id = row.wec_id
                    st.session_state.context_scroll_wec_id = row.wec_id
                    st.switch_page("pages/context.py")
    else:
        with st.container(border=True, key=f"wec-result-{row.text_id}"):
            if st.button(render_platform_markdown(row.content_display, image_paths), key=f"context-{row.text_id}", help="Open the recorded discussion", width="stretch"):
                save_search_state()
                st.session_state.context_wec_id = row.wec_id
                st.session_state.context_scroll_wec_id = row.wec_id
                st.switch_page("pages/context.py")

if results.empty:
    st.info("No matching texts on this page.")

save_search_state()
method_note("Select a concordance line to open its recorded discussion. Returning here restores your filters, display mode, and page.")

