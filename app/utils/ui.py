"""Shared Streamlit UI primitives."""

from __future__ import annotations

from html import escape

import streamlit as st

from .database import database_ready, emoji_image_paths
from .emoji_parser import render_platform_html


def inject_global_styles() -> None:
    st.markdown(
        """
        <style>
        :root {
          --wec-orange:#D96B20;
          --wec-orange-dark:#B95313;
          --wec-orange-soft:#FFF0E3;
          --wec-gold:#C49A35;
          --wec-gold-soft:#F7EECF;
          --wec-ink:#2A241C;
          --wec-muted:#756B5F;
          --wec-line:#E6DCCF;
        }
        .stApp { color:var(--wec-ink); }
        [data-testid="stSidebar"] { border-right:1px solid var(--wec-line); }
        .wec-sidebar-brand { display:flex; align-items:center; gap:.65rem; padding:.2rem 0 1rem; }
        .wec-sidebar-brand span:last-child, .wec-sidebar-brand small { display:block; }
        .wec-sidebar-brand small { color:var(--wec-muted); font-size:.72rem; }
        .wec-brand-mark { display:grid; place-items:center; width:2.25rem; height:2.25rem; flex-shrink:0; border-radius:.7rem; color:white; font-weight:700; background:linear-gradient(145deg,var(--wec-orange),var(--wec-gold)); }
        .wec-subtitle { color:var(--wec-muted); margin-top:-.4rem; margin-bottom:1.2rem; }
        .wec-method-note { padding:.8rem 1rem; border-radius:.75rem; background:var(--wec-gold-soft); color:var(--wec-muted); font-size:.86rem; }
        .wec-inline-emoji { white-space:nowrap; display:inline-flex; align-items:baseline; gap:.12em; }
        .wec-inline-emoji img { width:1em; height:1em; object-fit:contain; vertical-align:-.1em; }
        .wec-text { line-height:1.75; overflow-wrap:anywhere; }
        .wec-kwic { display:grid; grid-template-columns:minmax(0,1fr) auto minmax(0,1fr); gap:.6rem; align-items:center; padding:.65rem .25rem; border-bottom:1px solid var(--wec-line); }
        .wec-kwic .left { text-align:right; color:var(--wec-muted); }
        .wec-kwic .node { background:var(--wec-orange-soft); color:var(--wec-orange-dark); border-radius:.45rem; padding:.15rem .4rem; font-weight:600; }
        .wec-kwic .right { color:var(--wec-muted); }
        .wec-thread { border-left:3px solid var(--wec-gold); padding-left:1rem; margin:.7rem 0; }
        .wec-thread.reply { margin-left:1.4rem; border-left-color:var(--wec-orange); }
        .wec-current-marker { display:inline-block; margin-bottom:.45rem; padding:.18rem .5rem; border-radius:999px; background:var(--wec-orange-soft); color:var(--wec-orange-dark); font-size:.78rem; font-weight:700; }
        .wec-current-anchor { display:block; height:0; scroll-margin-block:8rem; }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.wec-current-anchor) { border:2px solid var(--wec-orange); box-shadow:0 0 0 4px rgba(217,107,32,.10); }
        .wec-source-chip { display:inline-block; padding:.12rem .45rem; border-radius:999px; background:var(--wec-gold-soft); color:var(--wec-muted); font-size:.76rem; font-weight:700; }
        .wec-social-text { border-left:3px solid var(--wec-gold); padding-left:.9rem; margin-top:.55rem; }
        .wec-social-reply { border-left:3px solid var(--wec-orange); padding-left:.9rem; margin-top:.55rem; }
        [class*="st-key-wec-result-"] { cursor:pointer; transition:box-shadow .16s ease, transform .16s ease; }
        [class*="st-key-wec-result-"]:hover { box-shadow:0 5px 18px rgba(185,83,19,.10); transform:translateY(-1px); }
        [class*="st-key-wec-result-"] div[data-testid="stButton"] > button { width:100%; min-height:3.2rem; justify-content:flex-start; text-align:left; white-space:normal; cursor:pointer; background:transparent; color:var(--wec-ink); border:0; padding:.7rem .25rem; box-shadow:none; }
        [class*="st-key-wec-result-"] div[data-testid="stButton"] > button:hover { background:var(--wec-orange-soft); color:var(--wec-ink); border:0; }
        [class*="st-key-wec-result-"] div[data-testid="stButton"] > button p { width:100%; text-align:left; white-space:normal; line-height:1.75; font-size:1rem; }
        [class*="st-key-wec-result-"] div[data-testid="stButton"] > button strong { background:var(--wec-orange-soft); color:var(--wec-orange-dark); border-radius:.35rem; padding:.08rem .25rem; }
        .wec-meta { color:var(--wec-muted); font-size:.8rem; }
        div[data-testid="stMetric"] { border:1px solid var(--wec-line); border-radius:.8rem; padding:.85rem 1rem; background:#FFFDF9; }
        div[data-baseweb="tab-list"] { gap:.25rem; }
        button[data-baseweb="tab"] { border-radius:.6rem .6rem 0 0; }
        .stButton>button[kind="primary"], .stFormSubmitButton>button { background:var(--wec-orange); border-color:var(--wec-orange); }
        .stButton>button[kind="primary"]:hover, .stFormSubmitButton>button:hover { background:var(--wec-orange-dark); border-color:var(--wec-orange-dark); }
        @media (max-width:700px) {
          .wec-kwic { grid-template-columns:1fr; }
          .wec-kwic .left { text-align:left; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str) -> None:
    st.title(title)
    st.markdown(f'<div class="wec-subtitle">{escape(subtitle)}</div>', unsafe_allow_html=True)


def require_database() -> bool:
    if database_ready():
        return True
    st.info("Choose a local corpus or a synthetic example to use this view.")
    st.page_link("pages/data_manager.py", label="Open Corpus Manager")
    return False


def method_note(text: str) -> None:
    st.markdown(f'<div class="wec-method-note">{escape(text)}</div>', unsafe_allow_html=True)


def show_platform_forms(forms: list[str] | tuple[str, ...], *, limit: int = 30) -> None:
    """Show available native emoji images beside their exact searchable names."""
    paths = emoji_image_paths()
    shown = [form for form in forms if form in paths][:limit]
    if not shown:
        return
    html = " ".join(
        f'<span style="display:inline-block;margin:.25rem .55rem .25rem 0">'
        f'{render_platform_html(form, paths)}</span>' for form in shown
    )
    st.markdown(f'<div class="wec-text">{html}</div>', unsafe_allow_html=True)

