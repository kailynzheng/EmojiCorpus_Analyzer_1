from utils.emoji_parser import occurrence_attributes, parse_emojis


def _attrs(text: str):
    matches = [m for m in parse_emojis(text, {"[允悲]"}) if m.is_formal]
    return occurrence_attributes(text, matches[0], matches)


def test_sentence_initial_medial_final_and_standalone():
    assert _attrs("[允悲]今天很好。")["sentence_position"] == "initial"
    assert _attrs("今天[允悲]很好。")["sentence_position"] == "medial"
    assert _attrs("今天很好[允悲]。")["sentence_position"] == "final"
    assert _attrs("#话题#[允悲]！")["sentence_position"] == "standalone"


def test_punctuation_adjacency():
    assert _attrs("你好[允悲]！")["punctuation_position"] == "before"
    assert _attrs("你好，[允悲]继续")["punctuation_position"] == "after"
    assert _attrs("你好，[允悲]！")["punctuation_position"] == "between"


def test_topic_is_not_companion_text():
    assert _attrs("#话题#[允悲]")["accompanied_text"] is False

