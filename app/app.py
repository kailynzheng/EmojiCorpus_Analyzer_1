"""Local Streamlit entry point for EmojiCorpus_Analyzer_1."""

from __future__ import annotations

import streamlit as st

from utils.database import active_corpus
from utils.ui import inject_global_styles


st.set_page_config(
    page_title="EmojiCorpus_Analyzer_1",
    page_icon="🟠",
    layout="wide",
    initial_sidebar_state="expanded",
)
inject_global_styles()

pages = {
    "Corpus": [
        st.Page("pages/data_manager.py", title="Corpus Manager", default=True),
        st.Page("pages/overview.py", title="Corpus Overview", icon="📊"),
        st.Page("pages/search.py", title="Concordance", icon="🔎"),
        st.Page("pages/context.py", title="Thread Context", icon="🧵"),
        st.Page("pages/category.py", title="Source Labels", icon="🏷️"),
    ],
    "Analysis": [
        st.Page("pages/frequency.py", title="Emoji Frequency", icon="📈"),
        st.Page("pages/structure.py", title="Emoji Structure", icon="🧩"),
        st.Page("pages/collocation.py", title="Collocation", icon="🔗"),
        st.Page("pages/network.py", title="Co-occurrence Networks", icon="🕸️"),
    ],
    "Settings": [
        st.Page("pages/tokenization.py", title="Tokenization", icon="✂️"),
        st.Page("pages/about.py", title="About the Corpus", icon="📖"),
    ],
}

navigation = st.navigation(pages, position="sidebar")


with st.sidebar:
    st.markdown(
        """
        <div class="wec-sidebar-brand">
          <span class="wec-brand-mark" aria-hidden="true">E</span>
          <span><b>EmojiCorpus_Analyzer_1</b><small>Local corpus workbench</small></span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    corpus = active_corpus()
    if corpus:
        st.text(corpus.name)
        st.caption("Synthetic demo" if corpus.synthetic else "Local corpus")
navigation.run()

