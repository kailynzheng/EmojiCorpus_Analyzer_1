from utils.emoji_parser import parse_emojis


def test_unicode_verified_weibo_and_candidate_are_separate():
    matches = parse_emojis("你好😂[允悲][未知][超话]", {"[允悲]"})
    assert [(m.raw_form, m.emoji_class, m.is_formal) for m in matches] == [
        ("😂", "unicode", True),
        ("[允悲]", "platform", True),
        ("[未知]", "bracket_candidate", False),
    ]


def test_zwj_sequence_is_one_unicode_emoji():
    matches = parse_emojis("🧎🏻‍♀️", set())
    assert len(matches) == 1
    assert matches[0].raw_form == "🧎🏻‍♀️"

