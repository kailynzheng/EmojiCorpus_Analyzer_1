import math

import pandas as pd

from utils.analysis import collocation_counts, collocations_from_token_rows
from utils.tokenization import PositionTokenizer


def test_word_mode_protects_weibo_and_unicode_emoji_with_offsets():
    text = "我期待春天[期待]😊"
    tokenizer = PositionTokenizer("jieba", user_dictionary="期待春天", verified_platform={"[期待]"})
    tokens = tokenizer.tokenize(text, "word")
    values = [(token.text, token.token_type) for token in tokens]

    assert ("期待春天", "word") in values
    assert ("[期待]", "platform_emoji") in values
    assert ("😊", "unicode_emoji") in values
    emoji = next(token for token in tokens if token.text == "[期待]")
    assert text[emoji.char_start:emoji.char_end] == "[期待]"


def test_character_mode_keeps_emoji_and_punctuation_independent():
    tokenizer = PositionTokenizer("jieba", verified_platform={"[期待]"})
    tokens = tokenizer.tokenize("好，[期待]😊！", "character")

    assert [(token.text, token.token_type) for token in tokens] == [
        ("好", "han_character"),
        ("，", "punctuation"),
        ("[期待]", "platform_emoji"),
        ("😊", "unicode_emoji"),
        ("！", "punctuation"),
    ]


def test_stopword_filter_does_not_shrink_window_distance():
    text = "远词的[期待]近词"
    tokenizer = PositionTokenizer("jieba", user_dictionary="远词\n近词", verified_platform={"[期待]"})
    tokens = tokenizer.tokenize(text, "word")
    center = next(token for token in tokens if token.text == "[期待]")
    occurrences = pd.DataFrame([{
        "text_id": 1,
        "char_start": center.char_start,
        "char_end": center.char_end,
    }])
    left, right = collocation_counts(
        occurrences,
        {1: tokens},
        left_window=1,
        right_window=1,
        stopwords={"的"},
    )

    assert ("远词", "word") not in left
    assert left == {}
    assert right[("近词", "word")] == 1


def test_fast_collocation_does_not_require_corpus_marginals():
    text = "喜欢[期待]春天"
    tokenizer = PositionTokenizer("jieba", user_dictionary="喜欢\n春天", verified_platform={"[期待]"})
    tokens = tokenizer.tokenize(text, "word")
    center = next(token for token in tokens if token.text == "[期待]")
    occurrences = pd.DataFrame([{
        "text_id": 1,
        "char_start": center.char_start,
        "char_end": center.char_end,
    }])
    frame = collocations_from_token_rows(
        occurrences, {1: tokens}, 1, 1,
        marginal_counts=None, total_token_count=None,
    )

    assert set(frame["搭配项"]) == {"喜欢", "春天"}
    assert frame["共现次数"].sum() == 2
    assert all(math.isnan(value) for value in frame["MI"])


def test_invisible_format_mark_is_not_an_analysis_token():
    tokenizer = PositionTokenizer("jieba")
    tokens = tokenizer.tokenize("好\u200b消息", "word")
    assert "\u200b" not in [token.text for token in tokens]
