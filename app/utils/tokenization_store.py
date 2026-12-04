"""Persistent sidecar cache and version registry for tokenization."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Iterable, Mapping

import duckdb
import pandas as pd

from .database import DATA_HOME, corpus_key, data_version
from .tokenization import PositionTokenizer, TokenRecord, tokenizer_release


STORE_PATH = DATA_HOME / "derived" / "tokenization_cache.duckdb"


def _connect() -> duckdb.DuckDBPyConnection:
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    con = duckdb.connect(str(STORE_PATH))
    con.execute("""
        CREATE TABLE IF NOT EXISTS tokenization_versions(
          version_id VARCHAR PRIMARY KEY,
          tokenizer_name VARCHAR,
          tokenizer_release VARCHAR,
          dictionary_text VARCHAR,
          stopwords_text VARCHAR,
          note VARCHAR,
          created_at TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS active_versions(
          corpus_key VARCHAR PRIMARY KEY,
          version_id VARCHAR,
          updated_at TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS tokenized_texts(
          corpus_key VARCHAR,
          data_version VARCHAR,
          version_id VARCHAR,
          mode VARCHAR,
          text_id BIGINT,
          content_hash VARCHAR,
          tokens_json VARCHAR,
          token_count INTEGER,
          corrected BOOLEAN,
          updated_at TIMESTAMP,
          PRIMARY KEY(corpus_key,version_id,mode,text_id)
        );
        CREATE TABLE IF NOT EXISTS token_corrections(
          corpus_key VARCHAR,
          version_id VARCHAR,
          mode VARCHAR,
          text_id BIGINT,
          content_hash VARCHAR,
          tokens_json VARCHAR,
          note VARCHAR,
          updated_at TIMESTAMP,
          PRIMARY KEY(corpus_key,version_id,mode,text_id)
        );
        CREATE TABLE IF NOT EXISTS analysis_cache(
          corpus_key VARCHAR,
          data_version VARCHAR,
          version_id VARCHAR,
          cache_kind VARCHAR,
          parameters_hash VARCHAR,
          payload_json VARCHAR,
          updated_at TIMESTAMP,
          PRIMARY KEY(corpus_key,version_id,cache_kind,parameters_hash)
        );
    """)
    return con


def create_version(
    tokenizer_name: str,
    dictionary_text: str = "",
    stopwords_text: str = "",
    note: str = "",
) -> str:
    release = tokenizer_release(tokenizer_name)
    payload = json.dumps(
        [tokenizer_name, release, dictionary_text, stopwords_text],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    version_id = f"{tokenizer_name}-{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:12]}"
    con = _connect()
    try:
        con.execute(
            "INSERT OR IGNORE INTO tokenization_versions VALUES (?,?,?,?,?,?,?)",
            [version_id, tokenizer_name, release, dictionary_text, stopwords_text, note, datetime.now()],
        )
    finally:
        con.close()
    return version_id


def ensure_default_version() -> str:
    version_id = create_version("jieba", note="Default jieba configuration")
    key = corpus_key()
    con = _connect()
    try:
        row = con.execute("SELECT version_id FROM active_versions WHERE corpus_key=?", [key]).fetchone()
        if not row:
            con.execute("INSERT INTO active_versions VALUES (?,?,?)", [key, version_id, datetime.now()])
            return version_id
        return str(row[0])
    finally:
        con.close()


def list_versions() -> list[dict[str, object]]:
    con = _connect()
    try:
        columns = [column[0] for column in con.execute("DESCRIBE tokenization_versions").fetchall()]
        return [dict(zip(columns, row)) for row in con.execute("SELECT * FROM tokenization_versions ORDER BY created_at DESC").fetchall()]
    finally:
        con.close()


def set_active_version(version_id: str) -> None:
    con = _connect()
    try:
        con.execute("DELETE FROM active_versions WHERE corpus_key=?", [corpus_key()])
        con.execute("INSERT INTO active_versions VALUES (?,?,?)", [corpus_key(), version_id, datetime.now()])
    finally:
        con.close()


def active_version() -> dict[str, object]:
    version_id = ensure_default_version()
    con = _connect()
    try:
        row = con.execute("SELECT * FROM tokenization_versions WHERE version_id=?", [version_id]).fetchone()
        columns = [column[0] for column in con.execute("DESCRIBE tokenization_versions").fetchall()]
        if not row:
            raise RuntimeError("The active tokenizer version could not be found.")
        return dict(zip(columns, row))
    finally:
        con.close()


def make_tokenizer(verified_platform: Iterable[str]) -> PositionTokenizer:
    version = active_version()
    return PositionTokenizer(
        str(version["tokenizer_name"]),
        str(version["dictionary_text"] or ""),
        str(version["stopwords_text"] or ""),
        verified_platform,
    )


def _content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _decode_tokens(payload: str) -> list[TokenRecord]:
    return [TokenRecord(**item) for item in json.loads(payload)]


def get_cached_tokens(version_id: str, mode: str, text_id: int, content: str) -> list[TokenRecord] | None:
    con = _connect()
    try:
        correction = con.execute(
            "SELECT tokens_json,content_hash FROM token_corrections WHERE corpus_key=? AND version_id=? AND mode=? AND text_id=?",
            [corpus_key(), version_id, mode, text_id],
        ).fetchone()
        if correction and correction[1] == _content_hash(content):
            return _decode_tokens(correction[0])
        row = con.execute(
            "SELECT tokens_json,content_hash FROM tokenized_texts WHERE corpus_key=? AND version_id=? AND mode=? AND text_id=?",
            [corpus_key(), version_id, mode, text_id],
        ).fetchone()
        if row and row[1] == _content_hash(content):
            return _decode_tokens(row[0])
        return None
    finally:
        con.close()


def put_token_batch(version_id: str, mode: str, rows: list[tuple[int, str, list[TokenRecord]]]) -> None:
    if not rows:
        return
    source_version = data_version()
    key = corpus_key()
    values = [
        (
            key, source_version, version_id, mode, int(text_id), _content_hash(content),
            json.dumps([token.to_dict() for token in tokens], ensure_ascii=False),
            len(tokens), False, datetime.now(),
        )
        for text_id, content, tokens in rows
    ]
    con = _connect()
    try:
        columns = [
            "corpus_key", "data_version", "version_id", "mode", "text_id",
            "content_hash", "tokens_json", "token_count", "corrected", "updated_at",
        ]
        con.register("token_batch", pd.DataFrame(values, columns=columns))
        con.execute("INSERT OR REPLACE INTO tokenized_texts SELECT * FROM token_batch")
        con.unregister("token_batch")
    finally:
        con.close()


def tokenize_rows_cached(
    tokenizer: PositionTokenizer,
    version_id: str,
    rows: Iterable[tuple[int, str]],
    mode: str,
    include_topics: bool = False,
    persist: bool = True,
) -> dict[int, list[TokenRecord]]:
    """Tokenize a batch with one sidecar connection and correction priority."""

    source_rows = [(int(text_id), str(content or "")) for text_id, content in rows]
    if not source_rows:
        return {}
    if include_topics:
        return {
            text_id: tokenizer.tokenize(content, mode, include_topics=True)
            for text_id, content in source_rows
        }

    key = corpus_key()
    source_version = data_version()
    con = _connect()
    try:
        con.register(
            "requested_tokens",
            pd.DataFrame(
                [(text_id, _content_hash(content)) for text_id, content in source_rows],
                columns=["text_id", "content_hash"],
            ),
        )
        cached_rows = con.execute("""
            WITH candidates AS (
              SELECT c.text_id,c.tokens_json,2 priority
              FROM token_corrections c JOIN requested_tokens r USING(text_id)
              WHERE c.corpus_key=? AND c.version_id=? AND c.mode=?
                AND c.content_hash=r.content_hash
              UNION ALL
              SELECT t.text_id,t.tokens_json,1 priority
              FROM tokenized_texts t JOIN requested_tokens r USING(text_id)
              WHERE t.corpus_key=? AND t.version_id=? AND t.mode=?
                AND t.content_hash=r.content_hash
            )
            SELECT text_id,arg_max(tokens_json,priority) tokens_json
            FROM candidates GROUP BY text_id
        """, [key, version_id, mode, key, version_id, mode]).fetchall()
        result = {int(text_id): _decode_tokens(payload) for text_id, payload in cached_rows}
        missing: list[tuple[int, str, list[TokenRecord]]] = []
        for text_id, content in source_rows:
            if text_id not in result:
                tokens = tokenizer.tokenize(content, mode, include_topics=False)
                result[text_id] = tokens
                missing.append((text_id, content, tokens))
        if persist and missing:
            values = [
                (
                    key, source_version, version_id, mode, text_id,
                    _content_hash(content),
                    json.dumps([token.to_dict() for token in tokens], ensure_ascii=False),
                    len(tokens), False, datetime.now(),
                )
                for text_id, content, tokens in missing
            ]
            columns = [
                "corpus_key", "data_version", "version_id", "mode", "text_id",
                "content_hash", "tokens_json", "token_count", "corrected", "updated_at",
            ]
            con.register("token_batch", pd.DataFrame(values, columns=columns))
            con.execute("INSERT OR REPLACE INTO tokenized_texts SELECT * FROM token_batch")
            con.unregister("token_batch")
        con.unregister("requested_tokens")
        return result
    finally:
        con.close()


def save_correction(
    version_id: str,
    mode: str,
    text_id: int,
    content: str,
    tokens: list[TokenRecord],
    note: str = "",
) -> None:
    payload = json.dumps([token.to_dict() for token in tokens], ensure_ascii=False)
    con = _connect()
    try:
        con.execute(
            "INSERT OR REPLACE INTO token_corrections VALUES (?,?,?,?,?,?,?,?)",
            [corpus_key(), version_id, mode, int(text_id), _content_hash(content), payload, note, datetime.now()],
        )
        con.execute(
            "DELETE FROM analysis_cache WHERE corpus_key=? AND version_id=? AND cache_kind=?",
            [corpus_key(), version_id, f"marginal:{mode}"],
        )
    finally:
        con.close()


def tokenize_cached(
    tokenizer: PositionTokenizer,
    version_id: str,
    text_id: int,
    content: str,
    mode: str,
    include_topics: bool,
    persist: bool = True,
) -> list[TokenRecord]:
    # Topic inclusion changes the token stream and therefore must not reuse the
    # default topic-excluding persistent cache.
    cached = None if include_topics else get_cached_tokens(version_id, mode, text_id, content)
    if cached is not None:
        return cached
    tokens = tokenizer.tokenize(content, mode, include_topics)
    if persist and not include_topics:
        put_token_batch(version_id, mode, [(text_id, content, tokens)])
    return tokens


def cache_summary() -> list[tuple[object, ...]]:
    con = _connect()
    try:
        return con.execute("""
            SELECT version_id,mode,count(*) text_count,sum(token_count) token_count,
                   max(updated_at) updated_at
            FROM tokenized_texts WHERE corpus_key=?
            GROUP BY version_id,mode ORDER BY updated_at DESC
        """, [corpus_key()]).fetchall()
    finally:
        con.close()


def correction_count(version_id: str) -> int:
    con = _connect()
    try:
        return int(con.execute(
            "SELECT count(*) FROM token_corrections WHERE corpus_key=? AND version_id=?",
            [corpus_key(), version_id],
        ).fetchone()[0])
    finally:
        con.close()


def _parameters_hash(parameters: dict[str, object]) -> str:
    payload = json.dumps(parameters, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def get_marginal_cache(
    version_id: str,
    mode: str,
    parameters: dict[str, object],
) -> tuple[dict[tuple[str, str], int], int, int] | None:
    con = _connect()
    try:
        row = con.execute("""
            SELECT payload_json FROM analysis_cache
            WHERE corpus_key=? AND data_version=? AND version_id=?
              AND cache_kind=? AND parameters_hash=?
        """, [
            corpus_key(), data_version(), version_id,
            f"marginal:{mode}", _parameters_hash(parameters),
        ]).fetchone()
        if not row:
            return None
        payload = json.loads(row[0])
        counts = {
            (str(item[0]), str(item[1])): int(item[2])
            for item in payload.get("counts", [])
        }
        return counts, int(payload.get("total", 0)), int(payload.get("text_count", 0))
    finally:
        con.close()


def put_marginal_cache(
    version_id: str,
    mode: str,
    parameters: dict[str, object],
    counts: Mapping[tuple[str, str], int],
    total: int,
    text_count: int,
) -> None:
    payload = json.dumps(
        {
            "counts": [[text, token_type, int(count)] for (text, token_type), count in counts.items()],
            "total": int(total),
            "text_count": int(text_count),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    con = _connect()
    try:
        con.execute(
            "INSERT OR REPLACE INTO analysis_cache VALUES (?,?,?,?,?,?,?)",
            [
                corpus_key(), data_version(), version_id, f"marginal:{mode}",
                _parameters_hash(parameters), payload, datetime.now(),
            ],
        )
    finally:
        con.close()
