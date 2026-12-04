"""Position-preserving tokenization shared by collocation and network analysis."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import unicodedata
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Iterable

import jieba
import regex

from .emoji_parser import parse_emojis
from .preprocessing import MASKED_MENTION_RE, TOPIC_RE, URL_RE, sentence_spans


TOKENIZER_LABELS = {"jieba": "jieba", "ltp": "LTP", "pkuseg": "PKUSeg", "hanlp": "HanLP"}
EMOJI_TYPES = {"platform_emoji", "unicode_emoji"}
LTP_MODEL = "LTP/legacy"
LOCAL_LTP_MODEL = Path(os.environ.get(
    "ECA_LTP_MODEL_DIR", Path(__file__).resolve().parents[1] / "assets" / "models" / "LTP-legacy"
)).expanduser()


@dataclass(frozen=True)
class TokenRecord:
    token_index: int
    text: str
    token_type: str
    char_start: int
    char_end: int
    sentence_index: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def tokenizer_availability() -> dict[str, bool]:
    return {
        "jieba": True,
        "ltp": importlib.util.find_spec("ltp") is not None and LOCAL_LTP_MODEL.is_dir(),
        "pkuseg": importlib.util.find_spec("pkuseg") is not None,
        "hanlp": importlib.util.find_spec("hanlp") is not None,
    }


def tokenizer_release(name: str) -> str:
    if name == "jieba":
        return getattr(jieba, "__version__", "unknown")
    try:
        module = __import__(name)
        release = str(getattr(module, "__version__", "installed"))
        return f"{release}:{LTP_MODEL}" if name == "ltp" else release
    except Exception:
        return "not-installed"


def parse_user_dictionary(text: str) -> list[str]:
    words: list[str] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        word = line.split()[0]
        if word:
            words.append(word)
    return list(dict.fromkeys(words))


def parse_stopwords(text: str) -> set[str]:
    return {line.strip() for line in (text or "").splitlines() if line.strip() and not line.lstrip().startswith("#")}


def _mask_excluded(text: str, include_topics: bool) -> str:
    chars = list(text or "")
    patterns = [URL_RE, MASKED_MENTION_RE]
    if not include_topics:
        patterns.append(TOPIC_RE)
    for pattern in patterns:
        for match in pattern.finditer(text or ""):
            for index in range(match.start(), match.end()):
                chars[index] = " "
    return "".join(chars)


def _sentence_index(offset: int, spans: list[tuple[int, int, int]]) -> int:
    for index, start, end in spans:
        if start <= offset < max(end, start + 1):
            return index
    return spans[-1][0] if spans else 0


def _token_type(value: str) -> str:
    if not value:
        return "other"
    if all(unicodedata.category(char) == "Cf" for char in value):
        return "format"
    if all(unicodedata.category(char).startswith("P") for char in value):
        return "punctuation"
    if all("\u3400" <= char <= "\u9fff" for char in value):
        return "word"
    if value.isdigit():
        return "number"
    if regex.fullmatch(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", value):
        return "latin"
    return "word"


@lru_cache(maxsize=4)
def _load_ltp_backend(user_words: tuple[str, ...]):
    """Load one local CPU-oriented LTP model per user-dictionary version."""

    from ltp import LTP  # type: ignore[import-not-found]

    backend = LTP(str(LOCAL_LTP_MODEL))
    if user_words:
        backend.add_words(list(user_words), freq=2)
    return backend


class PositionTokenizer:
    """Segment text without losing source character offsets or emoji identity."""

    def __init__(
        self,
        tokenizer_name: str = "jieba",
        user_dictionary: str = "",
        stopwords: str = "",
        verified_platform: Iterable[str] = (),
    ) -> None:
        availability = tokenizer_availability()
        if tokenizer_name not in availability:
            raise ValueError(f"Unknown tokenizer {tokenizer_name!r}.")
        if not availability[tokenizer_name]:
            raise RuntimeError(f"{TOKENIZER_LABELS[tokenizer_name]} requires an installed package and configured model if applicable.")
        self.name = tokenizer_name
        self.stopwords = parse_stopwords(stopwords)
        self.verified_platform = set(verified_platform)
        self.user_words = parse_user_dictionary(user_dictionary)
        self._backend = self._create_backend()

    def _create_backend(self):
        if self.name == "jieba":
            backend = jieba.Tokenizer()
            for word in self.user_words:
                backend.add_word(word)
            return backend
        if self.name == "ltp":
            return _load_ltp_backend(tuple(self.user_words))
        if self.name == "pkuseg":
            import pkuseg  # type: ignore[import-not-found]

            return pkuseg.pkuseg(user_dict=self.user_words or None)
        # HanLP models are intentionally not auto-downloaded. A locally
        # configured callable tokenizer may be supplied by an installed HanLP.
        import hanlp  # type: ignore[import-not-found]

        model_name = getattr(hanlp.pretrained.tok, "COARSE_ELECTRA_SMALL_ZH", None)
        if not model_name:
            raise RuntimeError("This HanLP installation has no configured Chinese tokenizer model.")
        return hanlp.load(model_name)

    def _word_spans(self, segment: str, base: int) -> list[tuple[str, int, int]]:
        if not segment:
            return []
        if self.name == "jieba":
            return [(word, base + start, base + end) for word, start, end in self._backend.tokenize(segment)]
        if self.name == "ltp":
            output = self._backend.pipeline([segment], tasks=["cws"])
            words = list(output.cws[0] if output.cws and isinstance(output.cws[0], (list, tuple)) else output.cws)
        else:
            words = list(self._backend.cut(segment)) if self.name == "pkuseg" else list(self._backend(segment))
        result: list[tuple[str, int, int]] = []
        cursor = 0
        for word in words:
            value = str(word)
            start = segment.find(value, cursor)
            if start < 0:
                start = cursor
            end = start + len(value)
            result.append((value, base + start, base + end))
            cursor = end
        return result

    def tokenize(self, text: str, mode: str = "word", include_topics: bool = False) -> list[TokenRecord]:
        if mode not in {"word", "character"}:
            raise ValueError("Choose word or character mode.")
        original = text or ""
        masked = _mask_excluded(original, include_topics)
        spans = sentence_spans(original)
        emoji_matches = [match for match in parse_emojis(masked, self.verified_platform) if match.is_formal]
        raw: list[tuple[str, str, int, int]] = []
        cursor = 0

        def add_plain(start: int, end: int) -> None:
            segment = masked[start:end]
            if mode == "word":
                for value, token_start, token_end in self._word_spans(segment, start):
                    if value and not value.isspace() and not all(unicodedata.category(char) == "Cf" for char in value):
                        raw.append((value, _token_type(value), token_start, token_end))
            else:
                for match in regex.finditer(r"\X", segment):
                    value = match.group()
                    if not value.isspace() and not all(unicodedata.category(char) == "Cf" for char in value):
                        token_type = "han_character" if regex.fullmatch(r"\p{Han}", value) else _token_type(value)
                        raw.append((value, token_type, start + match.start(), start + match.end()))

        for emoji in emoji_matches:
            add_plain(cursor, emoji.start)
            emoji_type = "platform_emoji" if emoji.emoji_class == "platform" else "unicode_emoji"
            raw.append((emoji.raw_form, emoji_type, emoji.start, emoji.end))
            cursor = emoji.end
        add_plain(cursor, len(masked))
        raw.sort(key=lambda item: (item[2], item[3]))
        return [
            TokenRecord(index, value, token_type, start, end, _sentence_index(start, spans))
            for index, (value, token_type, start, end) in enumerate(raw)
        ]


def align_manual_tokens(
    original_text: str,
    token_texts: Iterable[str],
    verified_platform: Iterable[str],
    mode: str = "word",
    include_topics: bool = False,
) -> list[TokenRecord]:
    """Align a user-edited token sequence back to exact source offsets."""

    verified = set(verified_platform)
    spans = sentence_spans(original_text)
    masked = _mask_excluded(original_text, include_topics)
    cursor = 0
    records: list[TokenRecord] = []
    for value in [item for item in token_texts if item]:
        start = original_text.find(value, cursor)
        if start < 0 or masked[cursor:start].strip():
            raise ValueError(f"Could not locate token {value!r} in source order.")
        end = start + len(value)
        parsed = [match for match in parse_emojis(value, verified) if match.is_formal and match.start == 0 and match.end == len(value)]
        if parsed:
            token_type = "platform_emoji" if parsed[0].emoji_class == "platform" else "unicode_emoji"
        elif mode == "character" and regex.fullmatch(r"\p{Han}", value):
            token_type = "han_character"
        else:
            token_type = _token_type(value)
        records.append(TokenRecord(len(records), value, token_type, start, end, _sentence_index(start, spans)))
        cursor = end
    if masked[cursor:].strip():
        raise ValueError("The edit leaves part of the text uncovered. Retain all text and keep punctuation and emoji separate.")
    return records
