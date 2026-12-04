from io import BytesIO

import pandas as pd
import pytest

from utils import sentiment_lexicon as lexicon


def test_rejects_oversized_upload(monkeypatch):
    monkeypatch.setattr(lexicon, "MAX_UPLOAD_BYTES", 4)
    with pytest.raises(ValueError, match="50 MB"):
        lexicon.import_lexicon_bytes("lexicon.csv", b"word\nhello\n")


def test_rejects_too_many_rows(monkeypatch):
    monkeypatch.setattr(lexicon, "MAX_TABLE_ROWS", 1)
    with pytest.raises(ValueError, match="500,000 rows"):
        lexicon._read_table("lexicon.csv", "word\na\nb\n".encode())


def test_import_and_exact_sentiment_annotation(tmp_path, monkeypatch):
    root = tmp_path / "dlut"
    monkeypatch.setattr(lexicon, "LEXICON_ROOT", root)
    monkeypatch.setattr(lexicon, "RAW_ROOT", root / "raw")
    monkeypatch.setattr(lexicon, "LEXICON_DB", root / "dlut_sentiment.duckdb")
    frame = pd.DataFrame({
        "词语": ["期待", "失望", "期待"],
        "词性种类": ["动词", "动词", "名词"],
        "情感分类": ["PF", "NB", "PB"],
        "强度": [5, 7, 3],
        "极性": [1, 2, 1],
        "辅助情感分类": [None, "NA", None],
        "强度.1": [None, 3, None],
        "极性.1": [None, 2, None],
    })
    buffer = BytesIO()
    frame.to_excel(buffer, index=False)

    report = lexicon.import_lexicon_bytes("情感词汇本体.xlsx", buffer.getvalue())
    assert report["entries"] == 3
    assert report["distinct_words"] == 2
    annotated = lexicon.annotate_frame(
        pd.DataFrame({"搭配项": ["期待", "[期待]", "失望"]}),
        "搭配项",
    )

    expected = annotated.set_index("搭配项")
    assert bool(expected.loc["期待", "sentiment_matched"])
    assert set(expected.loc["期待", "sentiment_categories"].split(" / ")) == {"PB · 喜爱", "PF · 思"}
    assert expected.loc["期待", "sentiment_strength"] == 5
    assert not bool(expected.loc["[期待]", "sentiment_matched"])
    assert set(expected.loc["失望", "sentiment_categories"].split(" / ")) == {"NA · 愤怒", "NB · 悲伤"}
    assert "NA" in lexicon.sentiment_categories()
