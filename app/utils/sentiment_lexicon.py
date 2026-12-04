"""Import and query the DLUT Chinese Emotion Ontology without altering corpus data."""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Iterable

import duckdb
import pandas as pd

from .database import DATA_HOME


LEXICON_ROOT = DATA_HOME / "lexicons" / "dlut"
RAW_ROOT = LEXICON_ROOT / "raw"
LEXICON_DB = LEXICON_ROOT / "dlut_sentiment.duckdb"
OFFICIAL_URL = "https://ir.dlut.edu.cn/info/1013/1142.htm"
CITATION = "Xu Linhong, Lin Hongfei, Pan Yu, Ren Hui, and Chen Jianmei (2008). Construction of an emotion lexicon ontology [in Chinese]. Journal of the China Society for Scientific and Technical Information, 27(2), 180–185."
ALLOWED_SUFFIXES = {".xlsx", ".xls", ".csv"}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 1_000
MAX_ARCHIVE_MEMBER_BYTES = 100 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200
MAX_TABLE_ROWS = 500_000
MAX_TABLE_COLUMNS = 200
EMOTION_LABELS = {
    "PA": "快乐", "PE": "安心", "PD": "尊敬", "PH": "赞扬", "PG": "相信",
    "PB": "喜爱", "PK": "祝愿", "NA": "愤怒", "NB": "悲伤", "NJ": "失望",
    "NH": "疚", "PF": "思", "NI": "慌", "NC": "恐惧", "NG": "羞",
    "NE": "烦闷", "ND": "憎恶", "NN": "贬责", "NK": "妒忌", "NL": "怀疑",
    "PC": "惊奇",
}


def _safe_name(name: str) -> str:
    clean = re.sub(r"[^0-9A-Za-z._\-\u4e00-\u9fff]+", "_", Path(name).name)
    return clean or "dlut_sentiment_ontology"


def _read_table(name: str, payload: bytes) -> tuple[pd.DataFrame, str]:
    if len(payload) > MAX_ARCHIVE_MEMBER_BYTES:
        raise ValueError("The selected table is larger than 100 MB after extraction.")
    suffix = Path(name).suffix.lower()
    if suffix == ".zip":
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            if len(archive.infolist()) > MAX_ARCHIVE_MEMBERS:
                raise ValueError("The archive contains too many files.")
            candidates = [
                item for item in archive.namelist()
                if not item.endswith("/") and Path(item).suffix.lower() in ALLOWED_SUFFIXES
                and not Path(item).name.startswith(("~$", "."))
            ]
            if not candidates:
                raise ValueError("The archive contains no XLSX, XLS, or CSV lexicon file.")
            # Prefer modern spreadsheets, then the largest compatible file.
            candidates.sort(
                key=lambda item: (
                    {".xlsx": 0, ".xls": 1, ".csv": 2}[Path(item).suffix.lower()],
                    -archive.getinfo(item).file_size,
                )
            )
            selected = candidates[0]
            selected_info = archive.getinfo(selected)
            if selected_info.file_size > MAX_ARCHIVE_MEMBER_BYTES:
                raise ValueError("The selected archive member is larger than 100 MB.")
            if (
                selected_info.compress_size > 0
                and selected_info.file_size / selected_info.compress_size > MAX_COMPRESSION_RATIO
            ):
                raise ValueError("The selected archive member has an unsafe compression ratio.")
            return _read_table(selected, archive.read(selected))[0], selected
    if suffix in {".xlsx", ".xls"}:
        # `NA` is an official emotion code (愤怒), not a missing-value marker.
        frame = pd.read_excel(io.BytesIO(payload), keep_default_na=False)
        _check_table_size(frame)
        return frame, name
    if suffix == ".csv":
        last_error: Exception | None = None
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                frame = pd.read_csv(io.BytesIO(payload), encoding=encoding, keep_default_na=False)
                _check_table_size(frame)
                return frame, name
            except UnicodeDecodeError as exc:
                last_error = exc
        raise ValueError(f"Could not decode the CSV. {last_error}")
    raise ValueError("Select a ZIP, XLSX, XLS, or CSV file.")


def _check_table_size(frame: pd.DataFrame) -> None:
    if len(frame) > MAX_TABLE_ROWS:
        raise ValueError("The lexicon contains more than 500,000 rows.")
    if len(frame.columns) > MAX_TABLE_COLUMNS:
        raise ValueError("The lexicon contains more than 200 columns.")


def _normalized(value: object) -> str:
    return re.sub(r"[\s_（）()]+", "", str(value or "")).lower()


def _first(columns: list[str], aliases: Iterable[str], exclude: str = "") -> str | None:
    normalized_aliases = {_normalized(alias) for alias in aliases}
    for column in columns:
        value = _normalized(column)
        base = re.sub(r"\.\d+$", "", value)
        if exclude and exclude in value:
            continue
        if value in normalized_aliases or base in normalized_aliases:
            return column
    return None


def _ordered_matches(columns: list[str], keyword: str) -> list[str]:
    return [column for column in columns if keyword in _normalized(column)]


def detect_columns(frame: pd.DataFrame) -> dict[str, str | None]:
    """Detect official columns while retaining unknown source fields verbatim."""

    columns = [str(column) for column in frame.columns]
    word = _first(columns, ["词语", "词", "word", "term"])
    if word is None:
        raise ValueError(f"The word column is missing. Found {', '.join(columns)}.")
    categories = _ordered_matches(columns, "情感分类") or _ordered_matches(columns, "情感类别")
    strengths = _ordered_matches(columns, "强度")
    polarities = _ordered_matches(columns, "极性")
    secondary_category = next((column for column in categories if "辅助" in _normalized(column)), None)
    if secondary_category is None and len(categories) > 1:
        secondary_category = categories[1]
    primary_category = next((column for column in categories if column != secondary_category), None)
    return {
        "word": word,
        "pos": _first(columns, ["词性种类", "词性", "pos"]),
        "sense_count": _first(columns, ["词义数", "义项数", "sensecount"]),
        "sense_order": _first(columns, ["词义序号", "义项序号", "senseorder"]),
        "primary_category": primary_category,
        "primary_strength": strengths[0] if strengths else None,
        "primary_polarity": polarities[0] if polarities else None,
        "secondary_category": secondary_category,
        "secondary_strength": strengths[1] if len(strengths) > 1 else None,
        "secondary_polarity": polarities[1] if len(polarities) > 1 else None,
    }


def _text(value: object) -> str | None:
    if pd.isna(value):
        return None
    result = str(value).strip()
    return result or None


def _number(value: object) -> float | None:
    if pd.isna(value) or str(value).strip() == "":
        return None
    parsed = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    return None if pd.isna(parsed) else float(parsed)


def _cell(row: pd.Series, column: str | None) -> object:
    return row[column] if column is not None else None


def import_lexicon_bytes(filename: str, payload: bytes) -> dict[str, object]:
    """Preserve the upload and atomically build a query-only sidecar database."""

    if not payload:
        raise ValueError("The selected file is empty.")
    if len(payload) > MAX_UPLOAD_BYTES:
        raise ValueError("The selected file is larger than the 50 MB import limit.")
    frame, member_name = _read_table(filename, payload)
    frame = frame.dropna(how="all").copy()
    mapping = detect_columns(frame)
    rows: list[tuple[object, ...]] = []
    for source_row, (_, row) in enumerate(frame.iterrows(), 2):
        word = _text(_cell(row, mapping["word"]))
        if not word:
            continue
        raw = {
            str(column): (None if pd.isna(value) else str(value))
            for column, value in row.items()
        }
        rows.append((
            len(rows) + 1,
            source_row,
            word,
            _text(_cell(row, mapping["pos"])),
            _number(_cell(row, mapping["sense_count"])),
            _number(_cell(row, mapping["sense_order"])),
            _text(_cell(row, mapping["primary_category"])),
            _number(_cell(row, mapping["primary_strength"])),
            _text(_cell(row, mapping["primary_polarity"])),
            _text(_cell(row, mapping["secondary_category"])),
            _number(_cell(row, mapping["secondary_strength"])),
            _text(_cell(row, mapping["secondary_polarity"])),
            json.dumps(raw, ensure_ascii=False),
        ))
    if not rows:
        raise ValueError("The file contains no usable entries.")

    digest = hashlib.sha256(payload).hexdigest()
    imported_at = datetime.now()
    RAW_ROOT.mkdir(parents=True, exist_ok=True)
    raw_name = f"{digest[:12]}_{_safe_name(filename)}"
    raw_path = RAW_ROOT / raw_name
    if not raw_path.exists():
        raw_path.write_bytes(payload)

    LEXICON_ROOT.mkdir(parents=True, exist_ok=True)
    building = LEXICON_DB.with_suffix(".duckdb.building")
    if building.exists():
        building.unlink()
    con = duckdb.connect(str(building))
    try:
        con.execute("""
            CREATE TABLE metadata(
              source_name VARCHAR, archive_member VARCHAR, source_url VARCHAR,
              citation VARCHAR, sha256 VARCHAR, imported_at TIMESTAMP,
              source_rows BIGINT, imported_entries BIGINT, distinct_words BIGINT,
              detected_columns_json VARCHAR
            );
            CREATE TABLE entries(
              entry_id BIGINT PRIMARY KEY,
              source_row BIGINT,
              word VARCHAR,
              pos VARCHAR,
              sense_count DOUBLE,
              sense_order DOUBLE,
              primary_category VARCHAR,
              primary_strength DOUBLE,
              primary_polarity VARCHAR,
              secondary_category VARCHAR,
              secondary_strength DOUBLE,
              secondary_polarity VARCHAR,
              raw_fields_json VARCHAR
            );
        """)
        columns = [
            "entry_id", "source_row", "word", "pos", "sense_count", "sense_order",
            "primary_category", "primary_strength", "primary_polarity",
            "secondary_category", "secondary_strength", "secondary_polarity",
            "raw_fields_json",
        ]
        con.register("import_rows", pd.DataFrame(rows, columns=columns))
        con.execute("INSERT INTO entries SELECT * FROM import_rows")
        con.execute("CREATE INDEX entries_word_idx ON entries(word)")
        distinct_words = int(con.execute("SELECT count(DISTINCT word) FROM entries").fetchone()[0])
        con.execute(
            "INSERT INTO metadata VALUES (?,?,?,?,?,?,?,?,?,?)",
            [
                filename, member_name, OFFICIAL_URL, CITATION, digest, imported_at,
                len(frame), len(rows), distinct_words,
                json.dumps(mapping, ensure_ascii=False),
            ],
        )
        if int(con.execute("SELECT count(*) FROM entries").fetchone()[0]) != len(rows):
            raise RuntimeError("The imported lexicon entry count could not be verified.")
    finally:
        con.close()
    shutil.move(str(building), str(LEXICON_DB))
    return {
        "entries": len(rows),
        "distinct_words": distinct_words,
        "source_rows": len(frame),
        "sha256": digest,
        "raw_path": str(raw_path),
        "member_name": member_name,
        "mapping": mapping,
    }


def lexicon_ready() -> bool:
    if not LEXICON_DB.is_file() or LEXICON_DB.stat().st_size == 0:
        return False
    try:
        con = duckdb.connect(str(LEXICON_DB), read_only=True)
        try:
            return int(con.execute("SELECT count(*) FROM entries").fetchone()[0]) > 0
        finally:
            con.close()
    except Exception:
        return False


def metadata() -> dict[str, object] | None:
    if not lexicon_ready():
        return None
    con = duckdb.connect(str(LEXICON_DB), read_only=True)
    try:
        cursor = con.execute("SELECT * FROM metadata LIMIT 1")
        columns = [item[0] for item in cursor.description]
        row = cursor.fetchone()
        return dict(zip(columns, row)) if row else None
    finally:
        con.close()


def sentiment_categories() -> list[str]:
    if not lexicon_ready():
        return []
    con = duckdb.connect(str(LEXICON_DB), read_only=True)
    try:
        return [row[0] for row in con.execute("""
            SELECT category FROM (
              SELECT primary_category category FROM entries
              UNION SELECT secondary_category FROM entries
            ) WHERE category IS NOT NULL
                AND regexp_full_match(trim(category), '^[A-Z]{2}$')
            ORDER BY category
        """).fetchall()]
    finally:
        con.close()


def emotion_label(code: object) -> str:
    value = str(code or "").strip()
    return f"{value} · {EMOTION_LABELS[value]}" if value in EMOTION_LABELS else value


def display_categories(value: object) -> str | None:
    if value is None or pd.isna(value) or not str(value).strip():
        return None
    return " / ".join(emotion_label(part.strip()) for part in str(value).split(" / "))


def lookup(words: Iterable[str]) -> pd.DataFrame:
    """Return one exact-match aggregate row per word; never infer labels."""

    unique_words = list(dict.fromkeys(str(word) for word in words if str(word)))
    columns = [
        "word", "sentiment_matched", "sentiment_categories", "sentiment_strength",
        "sentiment_polarities", "sentiment_pos", "sentiment_senses",
    ]
    if not unique_words or not lexicon_ready():
        return pd.DataFrame(columns=columns)
    con = duckdb.connect(str(LEXICON_DB), read_only=True)
    try:
        con.register("requested_words", pd.DataFrame({"word": unique_words}))
        return con.execute("""
            SELECT e.word,
                   TRUE sentiment_matched,
                   string_agg(DISTINCT category, ' / ' ORDER BY category)
                       FILTER (WHERE category IS NOT NULL AND regexp_full_match(trim(category), '^[A-Z]{2}$')) sentiment_categories,
                   max(strength) FILTER (WHERE strength IS NOT NULL) sentiment_strength,
                   string_agg(DISTINCT polarity, ' / ' ORDER BY polarity)
                       FILTER (WHERE polarity IS NOT NULL AND trim(polarity)<>'') sentiment_polarities,
                   string_agg(DISTINCT pos, ' / ' ORDER BY pos)
                       FILTER (WHERE pos IS NOT NULL AND trim(pos)<>'') sentiment_pos,
                   count(DISTINCT entry_id) sentiment_senses
            FROM (
              SELECT e.*,e.primary_category category,e.primary_strength strength,e.primary_polarity polarity
              FROM entries e JOIN requested_words r USING(word)
              UNION ALL
              SELECT e.*,e.secondary_category category,e.secondary_strength strength,e.secondary_polarity polarity
              FROM entries e JOIN requested_words r USING(word)
              WHERE e.secondary_category IS NOT NULL OR e.secondary_strength IS NOT NULL OR e.secondary_polarity IS NOT NULL
            ) e
            GROUP BY e.word ORDER BY e.word
        """).df()
    finally:
        con.close()


def annotate_frame(frame: pd.DataFrame, word_column: str) -> pd.DataFrame:
    result = frame.copy()
    annotation = lookup(result[word_column].astype(str).tolist())
    if annotation.empty:
        result["sentiment_matched"] = False
        for column in [
            "sentiment_categories", "sentiment_category_codes", "sentiment_strength", "sentiment_polarities",
            "sentiment_pos", "sentiment_senses",
        ]:
            result[column] = None
        return result
    result = result.merge(annotation, how="left", left_on=word_column, right_on="word")
    result = result.drop(columns=["word"])
    result["sentiment_matched"] = result["sentiment_matched"].fillna(False).astype(bool)
    result["sentiment_category_codes"] = result["sentiment_categories"]
    result["sentiment_categories"] = result["sentiment_categories"].apply(display_categories)
    return result


def preview(word: str = "", limit: int = 100) -> pd.DataFrame:
    if not lexicon_ready():
        return pd.DataFrame()
    con = duckdb.connect(str(LEXICON_DB), read_only=True)
    try:
        if word:
            return con.execute("""
                SELECT word,pos,primary_category,primary_strength,primary_polarity,
                       secondary_category,secondary_strength,secondary_polarity
                FROM entries WHERE contains(word, ?) ORDER BY word,entry_id LIMIT ?
            """, [word, limit]).df()
        return con.execute("""
            SELECT word,pos,primary_category,primary_strength,primary_polarity,
                   secondary_category,secondary_strength,secondary_polarity
            FROM entries ORDER BY entry_id LIMIT ?
        """, [limit]).df()
    finally:
        con.close()
