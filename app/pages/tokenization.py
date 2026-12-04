from __future__ import annotations

import re

import pandas as pd
import streamlit as st

from utils.database import platform_forms, query_df, query_one
from utils.sentiment_lexicon import (
    CITATION,
    OFFICIAL_URL,
    import_lexicon_bytes,
    lexicon_ready,
    metadata as lexicon_metadata,
    preview as lexicon_preview,
)
from utils.tokenization import (
    TOKENIZER_LABELS,
    PositionTokenizer,
    align_manual_tokens,
    tokenizer_availability,
)
from utils.tokenization_store import (
    active_version,
    cache_summary,
    correction_count,
    create_version,
    list_versions,
    save_correction,
    set_active_version,
    tokenize_rows_cached,
)
from utils.ui import method_note, page_header, require_database, show_platform_forms
from utils.ui_labels import TEXT_ROLES


page_header("Tokenization", "Set the tokenizer, inspect token spans, and save local corrections.")
if not require_database():
    st.stop()


availability = tokenizer_availability()
verified_platform = platform_forms()
current = active_version()
current_id = str(current["version_id"])

c1, c2, c3 = st.columns(3)
c1.metric("Active version", current_id)
c2.metric("Tokenizer", TOKENIZER_LABELS.get(str(current["tokenizer_name"]), str(current["tokenizer_name"])))
c3.metric("Manual corrections", f"{correction_count(current_id):,}")
method_note(
    "Derived tokens and corrections are saved in the local data workspace."
)
show_platform_forms(verified_platform, limit=20)

version_tab, preview_tab, correction_tab, batch_tab, lexicon_tab = st.tabs([
    "Versions and dictionaries", "Preview", "Manual corrections", "Batch processing", "Research lexicons",
])

with version_tab:
    st.subheader("Create a version")
    tool_options = list(TOKENIZER_LABELS)
    selected_tool = st.selectbox(
        "Tokenizer",
        tool_options,
        index=tool_options.index(str(current["tokenizer_name"])) if str(current["tokenizer_name"]) in tool_options else 0,
        format_func=lambda name: f"{TOKENIZER_LABELS[name]}{' · installed' if availability[name] else ' · optional dependency'}",
    )
    if selected_tool == "ltp":
        st.caption("LTP uses the configured local model and runs on the CPU.")
    uploaded_dictionary = st.file_uploader("Upload user dictionary (UTF-8 text)", type=["txt"])
    uploaded_text = ""
    if uploaded_dictionary is not None:
        try:
            uploaded_text = uploaded_dictionary.getvalue().decode("utf-8-sig")
        except UnicodeDecodeError:
            st.error("Save the user dictionary as UTF-8 text.")
    dictionary_text = st.text_area(
        "User dictionary",
        value=uploaded_text or str(current["dictionary_text"] or ""),
        height=180,
        help="Enter one term per line. For jieba-style entries, the first field supplies the term. Both jieba and LTP can use these entries.",
    )
    stopwords_text = st.text_area(
        "Stopword list",
        value=str(current["stopwords_text"] or ""),
        height=140,
        help="Enter one stopword per line. Filtering happens after the window is selected and preserves token positions.",
    )
    note = st.text_input("Version note", placeholder="For example, added slang and names")
    if st.button("Create and activate version", type="primary"):
        if not availability[selected_tool]:
            st.error(f"Configure {TOKENIZER_LABELS[selected_tool]} before enabling it.")
        else:
            try:
                # Instantiate first so an unavailable local model cannot create
                # an unusable active version.
                PositionTokenizer(selected_tool, dictionary_text, stopwords_text, verified_platform)
                new_id = create_version(selected_tool, dictionary_text, stopwords_text, note)
                set_active_version(new_id)
                st.success(f"Tokenizer version {new_id} is active.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not activate this tokenizer. {exc}")

    st.subheader("Saved versions")
    versions = list_versions()
    if versions:
        version_frame = pd.DataFrame(versions)
        version_frame["Active"] = version_frame["version_id"].eq(current_id)
        st.dataframe(
            version_frame[["Active", "version_id", "tokenizer_name", "note"]].rename(columns={
                "version_id": "Version", "tokenizer_name": "Tokenizer", "note": "Note",
            }),
            hide_index=True,
            width="stretch",
        )
        activate_id = st.selectbox("Select a version", [str(item["version_id"]) for item in versions], index=0)
        if st.button("Activate selected version"):
            selected = next(item for item in versions if str(item["version_id"]) == activate_id)
            tool = str(selected["tokenizer_name"])
            if not availability.get(tool, False):
                st.error(f"Configure {TOKENIZER_LABELS.get(tool, tool)} before enabling it.")
            else:
                try:
                    PositionTokenizer(
                        tool,
                        str(selected["dictionary_text"] or ""),
                        str(selected["stopwords_text"] or ""),
                        verified_platform,
                    )
                    set_active_version(activate_id)
                    st.success("The selected tokenizer version is active.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not activate this version. {exc}")

with preview_tab:
    st.subheader("Inspect tokens")
    source_mode = st.radio("Preview source", ["Entered text", "Corpus record by Corpus ID"], horizontal=True)
    preview_text = ""
    preview_text_id: int | None = None
    if source_mode == "Entered text":
        preview_text = st.text_area("Text", value="我期待春天[期待]，也期待好消息😊！", height=120)
    else:
        preview_wec_id = st.text_input("Corpus ID", placeholder="For example, ECA-0000001")
        if preview_wec_id:
            row = query_one(
                "SELECT text_id,content_display FROM analysis.corpus_texts WHERE wec_id=?",
                [preview_wec_id.strip()],
            )
            if row:
                preview_text_id, preview_text = int(row[0]), str(row[1] or "")
                st.text(preview_text)
            else:
                st.warning("No record matches this Corpus ID.")
    preview_mode_label = st.radio("Analysis unit", ["Word", "Character (grapheme)"], horizontal=True)
    preview_topics = st.checkbox("Include topic text", value=False, key="token-preview-topics")
    if preview_text:
        preview_mode = "word" if preview_mode_label.startswith("Word") else "character"
        tokenizer = PositionTokenizer(
            str(current["tokenizer_name"]),
            str(current["dictionary_text"] or ""),
            str(current["stopwords_text"] or ""),
            verified_platform,
        )
        if preview_text_id is None:
            tokens = tokenizer.tokenize(preview_text, preview_mode, preview_topics)
        else:
            tokens = tokenize_rows_cached(
                tokenizer, current_id, [(preview_text_id, preview_text)], preview_mode,
                include_topics=preview_topics, persist=not preview_topics,
            )[preview_text_id]
        token_frame = pd.DataFrame([token.to_dict() for token in tokens])
        if not token_frame.empty:
            st.dataframe(
                token_frame.rename(columns={
                    "token_index": "Index", "text": "Token", "token_type": "Token type",
                    "char_start": "Character start", "char_end": "Character end", "sentence_index": "Sentence index",
                }),
                hide_index=True,
                width="stretch",
            )
            st.caption("Token sequence  " + " | ".join(token.text for token in tokens))

with correction_tab:
    st.subheader("Edit token boundaries")
    st.caption("Corrections apply to the matching text, tokenizer version, and analysis unit when topic text is excluded.")
    correction_wec_id = st.text_input("Corpus ID to edit", key="correction-wec-id")
    correction_mode_label = st.radio(
        "Unit to edit", ["Word", "Character (grapheme)"],
        horizontal=True, key="correction-mode",
    )
    correction_mode = "word" if correction_mode_label.startswith("Word") else "character"
    if st.button("Load current tokens", key="load-correction"):
        row = query_one(
            "SELECT text_id,content_display FROM analysis.corpus_texts WHERE wec_id=?",
            [correction_wec_id.strip()],
        ) if correction_wec_id else None
        if not row:
            st.error("No record matches this Corpus ID.")
        else:
            text_id, content = int(row[0]), str(row[1] or "")
            tokenizer = PositionTokenizer(
                str(current["tokenizer_name"]),
                str(current["dictionary_text"] or ""),
                str(current["stopwords_text"] or ""),
                verified_platform,
            )
            tokens = tokenize_rows_cached(tokenizer, current_id, [(text_id, content)], correction_mode)[text_id]
            st.session_state.correction_source = {
                "wec_id": correction_wec_id.strip(), "text_id": text_id,
                "content": content, "mode": correction_mode,
            }
            st.session_state.correction_tokens = " | ".join(token.text for token in tokens)
    correction_source = st.session_state.get("correction_source")
    if correction_source:
        st.text_area("Source text (read-only)", value=correction_source["content"], height=100, disabled=True)
        edited = st.text_area(
            "Edited token sequence",
            key="correction_tokens",
            height=140,
            help="Separate tokens with |. Keep tokens in source order and retain emoji and punctuation as separate tokens.",
        )
        correction_note = st.text_input("Correction note (optional)", key="correction-note")
        if st.button("Save correction", type="primary", key="save-correction"):
            if correction_source["mode"] != correction_mode:
                st.error("The analysis unit changed. Load the tokens again before saving.")
            else:
                token_texts = [part.strip() for part in re.split(r"\s*\|\s*", edited) if part.strip()]
                try:
                    corrected = align_manual_tokens(
                        correction_source["content"], token_texts, verified_platform,
                        mode=correction_mode, include_topics=False,
                    )
                    save_correction(
                        current_id, correction_mode, correction_source["text_id"],
                        correction_source["content"], corrected, correction_note,
                    )
                    st.success("Correction saved. Rerun the analysis with topic text excluded to apply it.")
                except ValueError as exc:
                    st.error(str(exc))

with batch_tab:
    st.subheader("Batch processing")
    st.warning("Initial processing can take time. You can restart a batch and reuse cached tokens for unchanged texts.")
    batch_modes = st.multiselect(
        "Analysis units to build", ["Word", "Character (grapheme)"],
        default=["Word"],
    )
    batch_types = st.multiselect(
        "Text roles", list(TEXT_ROLES), default=list(TEXT_ROLES),
        format_func=TEXT_ROLES.__getitem__,
    )
    batch_size = st.select_slider("Texts per batch", options=[250, 500, 1000, 2000], value=1000)
    if st.button("Start or resume tokenization", type="primary", key="batch-tokenize"):
        if not batch_modes or not batch_types:
            st.error("Select at least one analysis unit and one text role.")
        else:
            tokenizer = PositionTokenizer(
                str(current["tokenizer_name"]),
                str(current["dictionary_text"] or ""),
                str(current["stopwords_text"] or ""),
                verified_platform,
            )
            selected_types = batch_types
            total = int(query_one(
                "SELECT count(*) FROM analysis.corpus_texts WHERE text_type IN (SELECT UNNEST(?::VARCHAR[]))",
                [selected_types],
            )[0])
            progress = st.progress(0.0, text="Preparing batch tokenization…")
            for mode_label in batch_modes:
                token_mode = "word" if mode_label.startswith("Word") else "character"
                last_text_id = -1
                processed = 0
                while True:
                    frame = query_df("""
                        SELECT text_id,content_display FROM analysis.corpus_texts
                        WHERE text_type IN (SELECT UNNEST(?::VARCHAR[])) AND text_id>?
                        ORDER BY text_id LIMIT ?
                    """, [selected_types, last_text_id, batch_size])
                    if frame.empty:
                        break
                    rows = [(int(row.text_id), str(row.content_display or "")) for row in frame.itertuples(index=False)]
                    tokenize_rows_cached(tokenizer, current_id, rows, token_mode, persist=True)
                    last_text_id = rows[-1][0]
                    processed += len(rows)
                    fraction = processed / max(total, 1)
                    progress.progress(
                        min(fraction, 1.0),
                        text=f"{mode_label} processed {processed:,} of {total:,} texts",
                    )
            progress.progress(1.0, text="Batch tokenization complete.")
            st.success("Tokenization is cached for the selected scope.")

    summary = cache_summary()
    if summary:
        st.subheader("Cached tokens for this corpus")
        st.dataframe(
            pd.DataFrame([row[:4] for row in summary], columns=["Version", "Analysis unit", "Texts", "Tokens"]),
            hide_index=True,
            width="stretch",
        )

with lexicon_tab:
    st.subheader("Add an annotation resource")
    st.caption("The DLUT Chinese Emotion Ontology can be added locally for exact-token annotations.")
    st.subheader("DLUT Chinese Emotion Ontology")
    st.markdown(
        f"[DLUT resource page]({OFFICIAL_URL})  \n"
        "The resource page specifies research and teaching use and provides citation details."
    )
    st.caption(CITATION)
    if lexicon_ready():
        meta = lexicon_metadata() or {}
        m1, m2 = st.columns(2)
        m1.metric("Lexicon entries", f"{int(meta.get('imported_entries', 0)):,}")
        m2.metric("Distinct forms", f"{int(meta.get('distinct_words', 0)):,}")
        st.success("The ontology is available in Collocation and Emoji–word networks for exact-token annotation and filtering.")
    else:
        st.info("Download the resource from DLUT and select the file below to import it.")

    uploaded_lexicon = st.file_uploader(
        "Upload lexicon file",
        type=["zip", "xlsx", "xls", "csv"],
        key="dlut-lexicon-upload",
        help="Accepts the official ZIP or an extracted XLSX, XLS, or CSV file. The source file is retained locally.",
    )
    if st.button("Import and enable lexicon", type="primary", key="import-dlut-lexicon"):
        if uploaded_lexicon is None:
            st.error("Select the lexicon file first.")
        else:
            try:
                report = import_lexicon_bytes(uploaded_lexicon.name, uploaded_lexicon.getvalue())
                st.cache_data.clear()
                st.success(
                    f"Imported {report['entries']:,} entries and "
                    f"{report['distinct_words']:,} distinct forms."
                )
                st.rerun()
            except Exception as exc:
                st.error(f"Could not import the lexicon. {exc}")

    if lexicon_ready():
        query = st.text_input("Search lexicon entries", placeholder="Enter a word or substring", key="dlut-preview-query")
        lexicon_frame = lexicon_preview(query.strip(), 100)
        st.dataframe(
            lexicon_frame.rename(columns={
                "word": "Word", "pos": "Part of speech", "primary_category": "Primary category",
                "primary_strength": "Primary intensity", "primary_polarity": "Primary polarity",
                "secondary_category": "Secondary category", "secondary_strength": "Secondary intensity",
                "secondary_polarity": "Secondary polarity",
            }),
            hide_index=True,
            width="stretch",
        )
        method_note(
            "The lookup matches entire tokens to the lexicon's word field. "
            "For forms with multiple senses, the app shows listed categories and polarities and the highest available intensity."
        )
