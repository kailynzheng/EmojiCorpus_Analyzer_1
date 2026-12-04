"""Explain the analysis settings for the currently selected corpus."""

import streamlit as st

from utils.database import active_corpus
from utils.ui import page_header, require_database


page_header("About the Corpus", "Interpret counts and context for the selected index.")
if not require_database():
    st.stop()

corpus = active_corpus()
st.text(corpus.name)
st.text(f"Platform   {corpus.platform}")
st.caption("Synthetic example" if corpus.synthetic else "Local corpus")
st.markdown("""
### Forms and units

Platform emoji are the bracketed forms declared for the corpus. Unicode
entries come from the sequence rules. The concordance can also retrieve
bracket strings as candidates. Occurrence counts include repeats.
Text counts count each matching record once.

### Context

The thread view uses the post and parent links available in the input.
Position classes use a punctuation-based sentence division.
Role and domain comparisons describe the selected records.

### Local data

The application reads the active corpus locally. Personal indexes and
derived tokens have a separate local storage location. The corpus
owner controls what is shared.
""")
st.text(f"Index version   {corpus.version[:16]}")
