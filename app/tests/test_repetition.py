from utils.emoji_parser import detect_sequences, parse_emojis


VERIFIED = {"[允悲]", "[doge]"}


def patterns(text: str):
    matches = [m for m in parse_emojis(text, VERIFIED) if m.is_formal]
    return [item["pattern"] for item in detect_sequences(text, matches)]


def test_repetition_patterns():
    assert patterns("[允悲]") == ["single"]
    assert patterns("[允悲] [允悲]") == ["same_repeat"]
    assert patterns("[允悲][doge]") == ["mixed_sequence"]
    assert patterns("[允悲][doge][允悲][doge]") == ["cycle_repeat"]
    assert patterns("[允悲]文字[允悲]") == ["single", "single"]

