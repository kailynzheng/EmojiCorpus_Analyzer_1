from pathlib import Path

import duckdb
import pytest

from utils.database import inspect_corpus
from utils.emoji_parser import detect_sequences, occurrence_attributes, parse_emojis
from utils.preprocessing import extract_topics
from utils.rednote_import import import_rednote


DEMO = Path(__file__).resolve().parents[1] / "demo"


def test_topic_marker_and_field_boundaries():
    text = "[样例灯R]。\n[样例灯R] #园艺[话题]# [话题]"
    matches = parse_emojis(text, set(), platform_suffix="R")
    assert [m.raw_form for m in matches] == ["[样例灯R]", "[样例灯R]", "[话题]"]
    assert extract_topics(text)[0][0] == "园艺"
    formal = matches[:2]
    assert occurrence_attributes(text, formal[1], formal)["punctuation_position"] == "none"
    adjacent_fields = "[样例灯R]\n[样例灯R]"
    assert [
        row["pattern"] for row in detect_sequences(
            adjacent_fields, parse_emojis(adjacent_fields, set(), platform_suffix="R")
        )
    ] == ["single", "single"]


def test_native_import_preserves_note_parity_and_deeper_links(tmp_path):
    csv_index = import_rednote(DEMO / "rednote_native.csv", tmp_path)
    jsonl_index = import_rednote(DEMO / "rednote_native", tmp_path)
    assert import_rednote(DEMO / "rednote_native" / "comments.jsonl", tmp_path) == jsonl_index
    assert dict(inspect_corpus(jsonl_index).import_audit) == {
        "notes_read": 5, "comments_read": 9, "blank_notes": 1, "blank_comments": 1,
        "identical_note_fields": 1,
    }
    occurrence_rows = """
        SELECT t.text_id,e.raw_form,e.emoji_class,o.char_start,o.char_end,o.sentence_position
        FROM ling.emoji_occurrences o JOIN ling.emoji_types e USING(emoji_id)
        JOIN analysis.corpus_texts t USING(text_id) WHERE t.text_type='post'
        ORDER BY t.text_id,o.char_start
    """
    with duckdb.connect(str(csv_index), read_only=True) as csv_db:
        csv_notes = csv_db.execute("SELECT content_display FROM core.posts ORDER BY text_id").fetchall()
        csv_forms = csv_db.execute(occurrence_rows).fetchall()
    with duckdb.connect(str(jsonl_index), read_only=True) as db:
        assert csv_notes == db.execute("SELECT content_display FROM core.posts ORDER BY text_id").fetchall()
        assert csv_forms == db.execute(occurrence_rows).fetchall()
        assert db.execute("""
            SELECT c.text_id,p.text_id,p.text_type
            FROM analysis.corpus_texts c JOIN analysis.corpus_texts p ON c.parent_comment_key=p.comment_key
            ORDER BY c.text_id
        """).fetchall() == [(6, 5, "comment"), (7, 6, "reply")]
        assert db.execute("""
            SELECT relation_status,count(*) FROM analysis.corpus_texts GROUP BY 1 ORDER BY 1
        """).fetchall() == [("available", 8), ("missing_parent", 3), ("missing_post", 1)]
        spans = db.execute("""
            SELECT field_name,char_start,char_end FROM ling.source_fields WHERE text_id=2 ORDER BY field_name
        """).fetchall()
        assert spans == [("desc", 0, len(csv_notes[1][0])), ("title", 0, len(csv_notes[1][0]))]
        assert db.execute("""
            SELECT count(*) FROM information_schema.columns
            WHERE column_name IN ('nickname','xsec_token','note_id','comment_id')
        """).fetchone() == (0,)


def test_pair_requires_companion_file(tmp_path):
    (tmp_path / "notes.jsonl").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="both notes.jsonl and comments.jsonl"):
        import_rednote(tmp_path, tmp_path / "indices")
