"""Adapt the supported RedNote CSV and paired JSONL export layouts."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterator

from .corpus_import import Profile, index_corpus, source_rows
from .database import COLLECTIONS


def field_text(row: dict, field: str, location: str) -> str:
    if field not in row:
        raise ValueError(f"{location} is missing the {field} field.")
    value = row[field]
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{location} requires a string for {field}.")
    return value


def note_text(title: str, description: str) -> tuple[str, list[tuple[str, int, int]]]:
    """Compose one displayed note and record the origins of its character ranges."""

    if title.strip() and description.strip():
        if title == description:
            return title, [("title", 0, len(title)), ("desc", 0, len(title))]
        return title + "\n" + description, [
            ("title", 0, len(title)), ("desc", len(title) + 1, len(title) + 1 + len(description)),
        ]
    if title.strip():
        return title, [("title", 0, len(title))]
    if description.strip():
        return description, [("desc", 0, len(description))]
    return "", []


def adapted_rows(
    notes: Path, comments: Path | None, audit: dict[str, int],
) -> Iterator[tuple[int, dict]]:
    csv_input = notes.suffix.lower() == ".csv"
    input_role = "notes-csv" if csv_input else "notes"
    label_field = "search_word" if csv_input else "source_keyword"

    for row_number, row in source_rows(notes, csv_fields=("title", "desc")):
        label = f"Note record {row_number}"
        audit["notes_read"] += 1
        title = field_text(row, "title", label)
        description = field_text(row, "desc", label)
        source_id = str(row_number) if csv_input else field_text(row, "note_id", label).strip()
        if not source_id:
            raise ValueError(f"{label} has an empty note_id.")
        body, fields = note_text(title, description)
        if not body:
            audit["blank_notes"] += 1
            continue
        if len(fields) == 2 and title == description:
            audit["identical_note_fields"] += 1
        collection_label = field_text(row, label_field, label) if label_field in row else ""
        yield row_number, {
            "id": "note/" + source_id,
            "text": body,
            "role": "post",
            "domains": [collection_label] if collection_label.strip() else [],
            "_input_role": input_role,
            "_field_spans": fields,
        }

    if comments is None:
        return
    for row_number, row in source_rows(comments):
        label = f"Comment line {row_number}"
        audit["comments_read"] += 1
        identifier = field_text(row, "comment_id", label).strip()
        original = field_text(row, "note_id", label).strip()
        body = field_text(row, "content", label)
        parent = field_text(row, "parent_comment_id", label).strip()
        level = row.get("level")
        if not identifier or not original:
            raise ValueError(f"{label} requires nonempty comment_id and note_id.")
        if type(level) is not int or level not in (1, 2):
            raise ValueError(f"{label} requires level 1 or 2.")
        if not body.strip():
            audit["blank_comments"] += 1
            continue
        yield row_number, {
            "id": "comment/" + identifier,
            "post_id": "note/" + original,
            "parent_id": "comment/" + parent if level == 2 and parent else None,
            "role": "comment" if level == 1 else "reply",
            "text": body,
            "_input_role": "comments",
            "_field_spans": [("content", 0, len(body))],
        }


def import_rednote(
    source: Path,
    collections: Path = COLLECTIONS,
    *,
    name: str = "",
    synthetic: bool = False,
) -> Path:
    source = source.expanduser().resolve()
    if source.is_file() and source.suffix.lower() == ".csv":
        notes, comments = source, None
        input_format = "rednote-csv"
        default_name = "RedNote CSV notes"
    elif source.is_dir() or (
        source.is_file() and source.name in {"notes.jsonl", "comments.jsonl"}
    ):
        folder = source if source.is_dir() else source.parent
        notes, comments = folder / "notes.jsonl", folder / "comments.jsonl"
        if not notes.is_file() or not comments.is_file():
            raise ValueError("Select a folder containing both notes.jsonl and comments.jsonl.")
        input_format = "rednote-jsonl-pair"
        default_name = "RedNote JSONL discussions"
    else:
        raise ValueError("Select a RedNote CSV or a folder containing notes.jsonl and comments.jsonl.")

    corpus_name = name.strip() or default_name
    if len(corpus_name) > 100:
        raise ValueError("Use a corpus name of at most 100 characters.")
    profile = Profile(corpus_name, "rednote", "RedNote", (), (), synthetic)
    sources = {"notes": notes}
    if comments is not None:
        sources["comments"] = comments
    audit = {"notes_read": 0, "comments_read": 0, "blank_notes": 0,
             "blank_comments": 0, "identical_note_fields": 0}
    return index_corpus(
        sources, profile, input_format, lambda: adapted_rows(notes, comments, audit),
        collections, audit,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--name", default="")
    args = parser.parse_args()
    try:
        print(import_rednote(args.source, name=args.name))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
