"""Select a local corpus or build an index from normalized records."""

from pathlib import Path

import duckdb
import streamlit as st

from utils.corpus_import import import_corpus
from utils.database import COLLECTIONS, PROJECT_ROOT, activate_corpus, active_corpus, inspect_corpus
from utils.ui import page_header


page_header("EmojiCorpus_Analyzer_1", "Import a local corpus to start a concordance or emoji analysis.")


def open_corpus(path: str | Path) -> None:
    activate_corpus(path)
    st.switch_page("pages/overview.py")


def build_and_open(records: Path, profile: Path) -> None:
    try:
        with st.spinner("Building a local corpus index…"):
            index = import_corpus(records, profile)
        open_corpus(index)
    except ValueError as exc:
        st.error(str(exc))
    except (OSError, duckdb.Error):
        st.error("The index could not be built. Check the input files and write access to the local workspace.")


corpus = active_corpus()
if corpus:
    st.text(f"Active corpus   {corpus.name}")
    if corpus.synthetic:
        st.caption("Synthetic demo")
    if st.button("Return to corpus overview"):
        st.switch_page("pages/overview.py")

st.subheader("Import a corpus")
st.caption("Use the same normalized CSV or JSONL format and a platform profile for every social media source.")
with st.form("import-corpus"):
    records = st.text_input("Local CSV or JSONL path", placeholder="/path/to/records.jsonl")
    profile = st.text_input("Local platform profile path", placeholder="/path/to/profile.json")
    submitted = st.form_submit_button("Build index and open", type="primary")
if submitted:
    if records.strip() and profile.strip():
        build_and_open(Path(records.strip()), Path(profile.strip()))
    else:
        st.error("Enter both a records path and a platform profile path.")

st.subheader("Try with synthetic data")
st.caption("These examples contain constructed texts and invented emoji labels.")
demo = PROJECT_ROOT / "demo"
weibo, rednote = st.columns(2)
if weibo.button("Load Weibo example", width="stretch"):
    build_and_open(demo / "weibo.csv", demo / "weibo_profile.json")
if rednote.button("Load RedNote example", width="stretch"):
    build_and_open(demo / "rednote.jsonl", demo / "rednote_profile.json")

collections = {}
for path in sorted(COLLECTIONS.glob("*.duckdb")):
    try:
        item = inspect_corpus(path)
    except (ValueError, OSError):
        continue
    collections[path] = f"{item.name} · {item.version[:10]}"
if collections:
    st.subheader("Local collections")
    selected = st.selectbox("Corpus index", list(collections), format_func=collections.__getitem__)
    if st.button("Open selected collection"):
        open_corpus(selected)

with st.expander("Open an existing DuckDB corpus"):
    st.caption("Choose an analyzer index or compatible prepared WEC database on this computer. It is queried in read-only mode.")
    database = st.text_input("Local DuckDB path", placeholder="/path/to/corpus.duckdb")
    if st.button("Open DuckDB"):
        try:
            open_corpus(database.strip())
        except ValueError as exc:
            st.error(str(exc))
        except OSError:
            st.error("Check that the database is accessible.")
