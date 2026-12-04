from pathlib import Path
import json

import duckdb
import pytest

from utils.corpus_import import import_corpus
from utils.database import inspect_corpus
from utils.emoji_parser import parse_emojis
from utils.search import SearchFilters, build_search_query


DEMO = Path(__file__).resolve().parents[1] / "demo"


def test_declared_bracket_form_stays_atomic():
    matches = parse_emojis("[😂R]😂[unknown]", {"[😂R]"})
    assert [(m.raw_form, m.emoji_class, m.start, m.end) for m in matches] == [
        ("[😂R]", "platform", 0, 4),
        ("😂", "unicode", 4, 5),
        ("[unknown]", "bracket_candidate", 5, 14),
    ]


def test_profiles_import_distinct_classes_and_preserve_threads(tmp_path):
    libraries = tmp_path / "collections"
    for stem, filename, role_count, occurrences, cls in [
        ("weibo", "weibo.csv", 8, 6, "bracket_candidate"),
        ("rednote", "rednote.jsonl", 7, 8, "platform"),
    ]:
        profile = DEMO / f"{stem}_profile.json"
        source = DEMO / filename
        original = source.read_bytes()
        index = import_corpus(source, profile, libraries)
        assert import_corpus(source, profile, libraries) == index
        assert source.read_bytes() == original
        assert inspect_corpus(index).synthetic
        with duckdb.connect(str(index), read_only=True) as db:
            assert db.execute("SELECT count(*) FROM analysis.corpus_texts").fetchone()[0] == role_count
            assert db.execute("""
                SELECT count(*) FROM ling.emoji_occurrences JOIN ling.emoji_types USING (emoji_id)
                WHERE emoji_class='platform'
            """).fetchone()[0] == occurrences
            assert db.execute(
                "SELECT emoji_class FROM ling.emoji_types WHERE raw_form=?", ["[演示丸子R]"]
            ).fetchone()[0] == cls
            assert db.execute("""
                SELECT count(*) FROM analysis.corpus_texts WHERE text_type='reply'
                AND parent_comment_key IS NOT NULL
            """).fetchone()[0] == (1 if stem == "weibo" else 2)
            assert db.execute("""
                SELECT count(*) FROM ling.emoji_occurrences o
                JOIN ling.emoji_types e USING (emoji_id) JOIN analysis.corpus_texts t USING (text_id)
                WHERE substring(t.content_display,o.char_start+1,o.char_end-o.char_start)<>e.raw_form
            """).fetchone()[0] == 0
            sql, params = build_search_query(SearchFilters(emoji_channel_mode="platform_only"), 1, 0, count=True)
            assert db.execute(sql, params).fetchone()[0] == 4


def test_duplicate_ids_fail_without_publishing_an_index(tmp_path):
    source = tmp_path / "duplicate.csv"
    source.write_text("id,text\np,first\np,second\n", encoding="utf-8")
    collections = tmp_path / "collections"
    with pytest.raises(ValueError, match="unique"):
        import_corpus(source, DEMO / "weibo_profile.json", collections)
    assert list(collections.glob("*.duckdb")) == []


def test_platform_image_mapping_survives_the_common_import(tmp_path):
    source = tmp_path / "records.jsonl"
    source.write_text('{"id":"post-1","text":"[笑哭R]"}\n', encoding="utf-8")
    images = tmp_path / "emoji_images"
    images.mkdir()
    image = images / "笑哭R.png"
    image.write_bytes(bytes.fromhex("89504e470d0a1a0a"))
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({
        "schema_version": 1, "name": "Image test", "platform": "rednote",
        "platform_name": "RedNote", "native_emoji": ["[笑哭R]"],
        "native_emoji_images": {"[笑哭R]": "emoji_images/笑哭R.png"},
    }, ensure_ascii=False), encoding="utf-8")
    index = import_corpus(source, profile, tmp_path / "collections")
    with duckdb.connect(str(index), read_only=True) as db:
        actual = db.execute(
            "SELECT local_image_path FROM ling.emoji_types WHERE raw_form='[笑哭R]'"
        ).fetchone()[0]
    assert actual == str(image.resolve())
