"""Open a selected local corpus and scope every analysis to its identity."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

import duckdb
import pandas as pd
import streamlit as st

from .emoji_parser import PARSER_VERSION


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_HOME = (
    Path.home() / "Library" / "Application Support" / "EmojiCorpus_Analyzer_1"
    if sys.platform == "darwin"
    else Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "emoji-corpus-analyzer-1"
)
DATA_HOME = Path(os.environ.get("ECA_DATA_HOME", DEFAULT_DATA_HOME)).expanduser().resolve()
COLLECTIONS = DATA_HOME / "collections"
REQUIRED_COLUMNS = {
    "analysis.corpus_texts": "text_id wec_id text_type post_key comment_key parent_comment_key content_display relation_status thread_order",
    "core.posts": "text_id post_key",
    "core.comments": "text_type",
    "ling.emoji_types": "emoji_id raw_form emoji_class is_formal local_image_path",
    "ling.emoji_occurrences": "text_id emoji_id char_start char_end sentence_index sentence_position punctuation_position accompanied_text sequence_id",
    "ling.emoji_sequences": "sequence_id text_id pattern",
    "ling.post_domains": "post_key domain_id",
    "ling.source_domains": "domain_id domain_name",
    "ling.text_topics": "text_id topic_id",
    "ling.topics": "topic_id topic_text",
    "meta.settings": "key value",
}


@dataclass(frozen=True)
class Corpus:
    path: Path
    name: str
    platform: str
    native_class: str
    version: str
    synthetic: bool
    key: str
    input_format: str = ""
    import_audit: tuple[tuple[str, int], ...] = ()

    @property
    def native_label(self) -> str:
        return f"{self.platform} emoji"

    @property
    def is_rednote_export(self) -> bool:
        return self.input_format in {"rednote-csv", "rednote-jsonl-pair"}

    @property
    def group_label(self) -> str:
        return "Collection labels" if self.is_rednote_export else "Source domains"


def _read_connection(path: Path) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(path), read_only=True, config={"enable_external_access": "false"})


@lru_cache(maxsize=32)
def _inspect(path: Path, stamp: tuple[int, int, int, int]) -> Corpus:
    try:
        with _read_connection(path) as db:
            columns: dict[str, set[str]] = {}
            for schema, table, column in db.execute("""
                SELECT table_schema, table_name, column_name FROM information_schema.columns
            """).fetchall():
                columns.setdefault(f"{schema}.{table}", set()).add(column)
            for table, names in REQUIRED_COLUMNS.items():
                if not set(names.split()).issubset(columns.get(table, set())):
                    raise ValueError(f"This database is missing analyzer columns in {table}.")
            settings = dict(db.execute("SELECT key,value FROM meta.settings").fetchall())
    except duckdb.Error as exc:
        raise ValueError("The file could not be opened as a compatible DuckDB corpus.") from exc

    version = settings.get("data_version")
    if not version:
        raise ValueError("This database has no corpus version.")
    if settings.get("schema_version") in {"eca-1", "eca-2", "eca-3"}:
        name = settings.get("corpus_name")
        platform = settings.get("platform_name")
        if not name or not platform:
            raise ValueError("This index is missing its corpus or platform name.")
        native_class = "platform"
        synthetic = settings.get("source_kind") == "synthetic"
    elif version.startswith("PUBLIC-V"):
        name, platform, native_class, synthetic = "Local Weibo corpus", "Weibo", "weibo", False
    else:
        raise ValueError("Use an EmojiCorpus_Analyzer_1 index or a compatible prepared WEC database.")
    payload = f"{path}|{stamp}|{version}|{PARSER_VERSION}".encode("utf-8")
    audit = json.loads(settings.get("import_audit", "{}"))
    if not isinstance(audit, dict) or any(type(value) is not int for value in audit.values()):
        raise ValueError("This database has an invalid import audit record.")
    return Corpus(
        path, name, platform, native_class, version, synthetic, hashlib.sha256(payload).hexdigest(),
        settings.get("input_format", ""), tuple(audit.items()),
    )


def inspect_corpus(path: str | Path) -> Corpus:
    resolved = Path(path).expanduser().resolve()
    if resolved.suffix.lower() != ".duckdb" or not resolved.is_file():
        raise ValueError("Choose an existing local .duckdb file.")
    stat = resolved.stat()
    return _inspect(resolved, (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns))


def active_corpus() -> Corpus | None:
    path = st.session_state.get("eca_active_corpus")
    if path:
        try:
            return inspect_corpus(path)
        except (OSError, ValueError):
            return None
    return None


def activate_corpus(path: str | Path) -> Corpus:
    corpus = inspect_corpus(path)
    if st.session_state.get("eca_active_corpus") != str(corpus.path):
        for key in list(st.session_state):
            if key.startswith(("wec_", "context_", "search_", "correction", "structure-")):
                st.session_state.pop(key, None)
        st.session_state.eca_active_corpus = str(corpus.path)
    return corpus


def database_ready() -> bool:
    return active_corpus() is not None


@contextmanager
def connection() -> Iterator[duckdb.DuckDBPyConnection]:
    corpus = active_corpus()
    if corpus is None:
        raise ValueError("Choose a corpus before running an analysis.")
    with _read_connection(corpus.path) as db:
        yield db


def query_df(sql: str, params: list[Any] | tuple[Any, ...] | None = None) -> pd.DataFrame:
    with connection() as con:
        return con.execute(sql, params or []).df()


def query_one(sql: str, params: list[Any] | tuple[Any, ...] | None = None) -> tuple[Any, ...] | None:
    with connection() as con:
        return con.execute(sql, params or []).fetchone()


def data_version() -> str:
    corpus = active_corpus()
    return corpus.version if corpus else "missing"


def corpus_key() -> str:
    corpus = active_corpus()
    return corpus.key if corpus else "missing"


@st.cache_data(ttl=600, show_spinner=False)
def _platform_forms(key: str, native_class: str) -> tuple[str, ...]:
    result = query_df(
        "SELECT raw_form FROM ling.emoji_types WHERE is_formal AND emoji_class=? ORDER BY raw_form",
        [native_class],
    )
    return tuple(result["raw_form"])


def platform_forms() -> tuple[str, ...]:
    corpus = active_corpus()
    return _platform_forms(corpus.key, corpus.native_class)


def emoji_image_paths() -> dict[str, str]:
    corpus = active_corpus()
    if corpus is None:
        return {}
    frame = query_df(
        "SELECT raw_form, local_image_path FROM ling.emoji_types "
        "WHERE emoji_class=? AND local_image_path IS NOT NULL",
        [corpus.native_class],
    )
    images = {}
    for row in frame.itertuples():
        if corpus.native_class == "weibo":
            asset_root = (corpus.path.parent.parent / "assets" / "emoji").resolve()
            path = (corpus.path.parent.parent / row.local_image_path).resolve()
            valid = path.is_relative_to(asset_root)
        else:
            path = Path(row.local_image_path).resolve()
            valid = True
        if valid and path.is_file() and path.suffix.lower() in {".gif", ".png", ".webp", ".jpg", ".jpeg"}:
            images[row.raw_form] = str(path)
    return images
