"""Build a local corpus index from a declared profile and normalized records."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable, Iterator

import duckdb
import pandas as pd

from .database import COLLECTIONS, inspect_corpus
from .emoji_parser import BRACKET_RE, PARSER_VERSION, detect_sequences, occurrence_attributes, parse_emojis
from .preprocessing import extract_topics


SCHEMA_VERSION = "eca-3"
BATCH_SIZE = 2_000
SCHEMA = """
CREATE SCHEMA analysis;
CREATE SCHEMA core;
CREATE SCHEMA ling;
CREATE SCHEMA meta;
CREATE TABLE meta.settings(key VARCHAR PRIMARY KEY, value VARCHAR);
CREATE TEMP TABLE incoming(
    text_id BIGINT, source_id VARCHAR, text_type VARCHAR, content_display VARCHAR,
    original_id VARCHAR, parent_id VARCHAR, domains VARCHAR[]
);
CREATE TABLE ling.emoji_types(
    emoji_id BIGINT, raw_form VARCHAR, emoji_class VARCHAR, is_formal BOOLEAN,
    local_image_path VARCHAR
);
CREATE TABLE ling.emoji_occurrences(
    text_id BIGINT, emoji_id BIGINT, char_start INTEGER, char_end INTEGER,
    sentence_index INTEGER, sentence_position VARCHAR, punctuation_position VARCHAR,
    accompanied_text BOOLEAN, sequence_id BIGINT
);
CREATE TABLE ling.emoji_sequences(
    sequence_id BIGINT, text_id BIGINT, char_start INTEGER, char_end INTEGER,
    sequence_length INTEGER, pattern VARCHAR
);
CREATE TABLE ling.topics(topic_id BIGINT, topic_text VARCHAR);
CREATE TABLE ling.text_topics(text_id BIGINT, topic_id BIGINT, char_start INTEGER, char_end INTEGER);
CREATE TABLE ling.source_fields(
    text_id BIGINT, input_role VARCHAR, source_record BIGINT, field_name VARCHAR,
    char_start INTEGER, char_end INTEGER
);
"""


@dataclass(frozen=True)
class Profile:
    name: str
    platform: str
    platform_name: str
    native_emoji: tuple[str, ...]
    native_emoji_images: tuple[tuple[str, str], ...]
    synthetic: bool


def read_profile(path: Path) -> Profile:
    try:
        config = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeError) as exc:
        raise ValueError("The profile must be a valid UTF-8 JSON object.") from exc
    if not isinstance(config, dict) or config.get("schema_version") != 1:
        raise ValueError("The profile must declare schema_version 1.")
    fields = {}
    for key in ("name", "platform", "platform_name"):
        value = config.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > 100:
            raise ValueError(f"The profile field {key} must contain 1–100 characters.")
        fields[key] = value.strip()
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", fields["platform"]):
        raise ValueError("Use a lowercase platform identifier, such as rednote.")
    forms = config.get("native_emoji", [])
    if not isinstance(forms, list) or any(not isinstance(x, str) or not BRACKET_RE.fullmatch(x) for x in forms):
        raise ValueError("native_emoji must be an array of single bracketed labels such as [sample].")
    image_config = config.get("native_emoji_images", {})
    if not isinstance(image_config, dict) or any(
        form not in forms or not isinstance(value, str) or not value.strip()
        for form, value in image_config.items()
    ):
        raise ValueError("native_emoji_images must map listed native emoji to image paths.")
    image_root = path.resolve().parent
    images = []
    for form, value in image_config.items():
        candidate = Path(value)
        image_path = (image_root / candidate).resolve()
        if (candidate.is_absolute() or not image_path.is_relative_to(image_root)
                or image_path.suffix.lower() not in {".png", ".gif", ".webp", ".jpg", ".jpeg"}):
            raise ValueError(f"The image for {form} must be a relative PNG, GIF, WebP, or JPEG path inside the profile folder.")
        images.append((form, str(image_path)))
    synthetic = config.get("synthetic", False)
    if not isinstance(synthetic, bool):
        raise ValueError("The synthetic profile flag must be true or false.")
    return Profile(**fields, native_emoji=tuple(sorted(set(forms))),
                   native_emoji_images=tuple(sorted(images)), synthetic=synthetic)


def source_rows(path: Path, *, csv_fields: tuple[str, ...] = ("id", "text")) -> Iterator[tuple[int, dict]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        if path.suffix.lower() == ".csv":
            reader = csv.DictReader(handle, strict=True)
            names = reader.fieldnames or []
            if len(names) != len(set(names)) or not set(csv_fields).issubset(names):
                raise ValueError(f"The CSV header must include unique {' and '.join(csv_fields)} columns.")
            for row_num, row in enumerate(reader, start=2):
                if None in row:
                    raise ValueError(f"CSV record {row_num} has extra fields. Quote text containing commas.")
                yield row_num, row
        elif path.suffix.lower() == ".jsonl":
            for row_num, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except ValueError as exc:
                    raise ValueError(f"JSONL line {row_num} is invalid.") from exc
                if not isinstance(row, dict):
                    raise ValueError(f"JSONL line {row_num} must contain an object.")
                yield row_num, row
        else:
            raise ValueError("Choose a UTF-8 .csv or .jsonl corpus file.")


def normalize(row_num: int, row: dict, text_id: int) -> tuple:
    identifier = row.get("id")
    text = row.get("text")
    role = row.get("role") or "post"
    if not isinstance(identifier, str) or not identifier.strip():
        raise ValueError(f"Record {row_num} must have a nonempty string id.")
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"Record {row_num} must have nonempty text.")
    if role not in ("post", "comment", "reply"):
        raise ValueError(f"Record {row_num} must use post, comment, or reply as its role.")
    links = []
    for field in ("post_id", "parent_id"):
        link = row.get(field)
        if link is not None and not isinstance(link, str):
            raise ValueError(f"Record {row_num} must use a string for {field}.")
        links.append((link.strip() if link else "") or None)
    domains = row.get("domains") or []
    if isinstance(domains, str):
        domains = domains.split("|")
    if not isinstance(domains, list) or any(not isinstance(label, str) for label in domains):
        raise ValueError(f"Record {row_num} has invalid domains.")
    domains = list(dict.fromkeys(label.strip() for label in domains if label.strip()))
    return (text_id, identifier.strip(), role, text, *links, domains)


def insert_rows(db: duckdb.DuckDBPyConnection, table: str, rows: list[tuple]) -> None:
    if not rows:
        return
    db.register("eca_insert_batch", pd.DataFrame.from_records(rows))
    try:
        db.execute(f"INSERT INTO {table} SELECT * FROM eca_insert_batch")
    finally:
        db.unregister("eca_insert_batch")


def build_rows(
    db: duckdb.DuckDBPyConnection,
    rows: Iterator[tuple[int, dict]],
    profile: Profile,
    input_format: str,
) -> None:
    native_forms = set(profile.native_emoji)
    rednote_export = input_format in {"rednote-csv", "rednote-jsonl-pair"}
    forms = {(form, "platform", True): i for i, form in enumerate(profile.native_emoji, start=1)}
    topics: dict[str, int] = {}
    records, occurrences, sequences, topic_spans, source_fields = [], [], [], [], []
    sequence_count = 0
    text_count = 0

    def flush():
        for table, rows in (
            ("incoming", records), ("ling.emoji_occurrences", occurrences),
            ("ling.emoji_sequences", sequences), ("ling.text_topics", topic_spans),
            ("ling.source_fields", source_fields),
        ):
            insert_rows(db, table, rows)
            rows.clear()

    try:
        for text_count, (source_number, row) in enumerate(rows, start=1):
            record = normalize(source_number, row, text_count)
            records.append(record)
            text = record[3]
            if rednote_export:
                source_fields.extend(
                    (text_count, row["_input_role"], source_number, field, start, end)
                    for field, start, end in row["_field_spans"]
                )
            matches = parse_emojis(text, native_forms, platform_suffix="R" if rednote_export else None)
            formal = [match for match in matches if match.is_formal]
            groups = detect_sequences(text, formal)
            for index, group in enumerate(groups, start=sequence_count + 1):
                sequences.append((index, text_count, group["start"], group["end"], group["length"], group["pattern"]))
            group = 0
            for match in matches:
                while group < len(groups) and groups[group]["end"] <= match.start:
                    group += 1
                sequence_id = sequence_count + group + 1 if match.is_formal else None
                form = (match.raw_form, match.emoji_class, match.is_formal)
                emoji_id = forms.setdefault(form, len(forms) + 1)
                attributes = occurrence_attributes(text, match, formal) if match.is_formal else {}
                occurrences.append((
                    text_count, emoji_id, match.start, match.end, attributes.get("sentence_index"),
                    attributes.get("sentence_position"), attributes.get("punctuation_position"),
                    attributes.get("accompanied_text"), sequence_id,
                ))
            sequence_count += len(groups)
            for topic, start, end in extract_topics(text):
                topic_spans.append((text_count, topics.setdefault(topic, len(topics) + 1), start, end))
            if len(records) == BATCH_SIZE:
                flush()
    except (csv.Error, UnicodeDecodeError) as exc:
        raise ValueError("Could not decode the corpus as well-formed UTF-8 CSV or JSONL.") from exc

    if not text_count:
        raise ValueError("The corpus file has no records.")
    flush()
    if db.execute("SELECT 1 FROM incoming GROUP BY source_id HAVING count(*) > 1 LIMIT 1").fetchone():
        raise ValueError("Corpus ids must be unique.")
    image_paths = dict(profile.native_emoji_images)
    insert_rows(db, "ling.emoji_types", [
        (emoji_id, form, cls, is_formal, image_paths.get(form) if cls == "platform" else None)
        for (form, cls, is_formal), emoji_id in forms.items()
    ])
    insert_rows(db, "ling.topics", [(topic_id, topic) for topic, topic_id in topics.items()])


def build_tables(db: duckdb.DuckDBPyConnection) -> None:
    db.execute("""
        CREATE TABLE analysis.corpus_texts AS
        SELECT i.text_id, printf('ECA-%07d', i.text_id) wec_id, i.text_type,
               CASE WHEN i.text_type='post' THEN i.text_id ELSE original.text_id END post_key,
               CASE WHEN i.text_type<>'post' THEN i.text_id END comment_key,
               parent.text_id parent_comment_key, i.content_display,
               CASE
                   WHEN i.text_type='post' THEN 'available'
                   WHEN original.text_id IS NULL THEN 'missing_post'
                   WHEN i.text_type='reply' AND parent.text_id IS NULL THEN 'missing_parent'
                   ELSE 'available'
               END relation_status, i.text_id thread_order
        FROM incoming i
        LEFT JOIN incoming original ON i.original_id=original.source_id AND original.text_type='post'
        LEFT JOIN incoming parent ON i.text_type='reply' AND i.parent_id=parent.source_id
            AND parent.text_type IN ('comment','reply') AND parent.original_id=original.source_id
            AND parent.text_id<>i.text_id;
        CREATE VIEW core.posts AS SELECT * FROM analysis.corpus_texts WHERE text_type='post';
        CREATE VIEW core.comments AS SELECT * FROM analysis.corpus_texts WHERE text_type<>'post';
        CREATE TEMP TABLE domain_rows AS
        SELECT text_id post_key, unnest(CASE WHEN len(domains)=0 THEN ['未提供'] ELSE domains END) domain_name
        FROM incoming WHERE text_type='post';
        CREATE TABLE ling.source_domains AS
        SELECT row_number() OVER (ORDER BY domain_name) domain_id,domain_name
        FROM (SELECT DISTINCT domain_name FROM domain_rows);
        CREATE TABLE ling.post_domains AS
        SELECT post_key,domain_id FROM domain_rows JOIN ling.source_domains USING (domain_name);
    """)


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def import_corpus(source: Path, profile_path: Path, collections: Path = COLLECTIONS) -> Path:
    source = source.expanduser().resolve()
    profile = read_profile(profile_path.expanduser().resolve())
    if source.suffix.lower() not in {".csv", ".jsonl"} or not source.is_file():
        raise ValueError("Choose an existing local .csv or .jsonl corpus file.")
    return index_corpus(
        {"records": source}, profile, f"normalized-{source.suffix.lower()[1:]}",
        lambda: source_rows(source), collections,
    )


def index_corpus(
    sources: dict[str, Path],
    profile: Profile,
    input_format: str,
    rows: Callable[[], Iterator[tuple[int, dict]]],
    collections: Path,
    audit: dict[str, int] | None = None,
) -> Path:
    source_hashes = {role: sha256(path) for role, path in sources.items()}
    recipe = json.dumps(
        [SCHEMA_VERSION, PARSER_VERSION, input_format, source_hashes, asdict(profile)],
        ensure_ascii=False, sort_keys=True,
    )
    version = hashlib.sha256(recipe.encode("utf-8")).hexdigest()
    collections.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    collections.mkdir(exist_ok=True, mode=0o700)
    target = collections / f"{version}.duckdb"
    if target.exists():
        inspect_corpus(target)
        return target
    with TemporaryDirectory(prefix=".import-", dir=collections) as directory:
        index = Path(directory) / "index.duckdb"
        with duckdb.connect(str(index)) as db:
            db.execute(SCHEMA)
            build_rows(db, rows(), profile, input_format)
            build_tables(db)
            db.executemany("INSERT INTO meta.settings VALUES (?,?)", [
                ("schema_version", SCHEMA_VERSION), ("data_version", version),
                ("corpus_name", profile.name), ("platform", profile.platform),
                ("platform_name", profile.platform_name), ("emoji_parser_version", PARSER_VERSION),
                ("source_kind", "synthetic" if profile.synthetic else "local"),
                ("input_format", input_format), ("import_recipe", recipe),
                ("import_audit", json.dumps(audit or {}, sort_keys=True)),
            ])
        if {role: sha256(path) for role, path in sources.items()} != source_hashes:
            raise ValueError("The source changed during import. Retry with a stable file.")
        index.chmod(0o600)
        inspect_corpus(index)
        try:
            os.link(index, target)
        except FileExistsError:
            pass
    inspect_corpus(target)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("profile", type=Path)
    args = parser.parse_args()
    try:
        print(import_corpus(args.source, args.profile))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
