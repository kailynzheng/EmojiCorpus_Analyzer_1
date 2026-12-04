"""Unicode and declared platform emoji parsing and rendering."""

from __future__ import annotations

import base64
import html
import mimetypes
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import regex

from .preprocessing import TOPIC_RE, REDNOTE_TOPIC_MARKER, has_lexical_text, sentence_spans


PARSER_VERSION = "eca-emoji-parser-2"
EXCLUDED_BRACKET_MARKERS = {"[超话]"}
BRACKET_RE = re.compile(r"\[[^\[\]\r\n]{1,40}\]")
IMG_RE = re.compile(
    r'<img[^>]+(?:alt|title)="(\[[^"]+\])"[^>]+src="([^"]+)"',
    re.IGNORECASE,
)
UNICODE_EMOJI_RE = regex.compile(
    r"(?:\p{Regional_Indicator}{2}|[#*0-9]\uFE0F?\u20E3|"
    r"\p{Extended_Pictographic}(?:\uFE0F|\uFE0E)?(?:\p{Emoji_Modifier})?"
    r"(?:\u200D\p{Extended_Pictographic}(?:\uFE0F|\uFE0E)?"
    r"(?:\p{Emoji_Modifier})?)*)"
)
PUNCTUATION = set("，。！？；：、,.!?;:…—-（）()【】[]《》“”‘’\"'")


@dataclass(frozen=True)
class EmojiMatch:
    raw_form: str
    emoji_class: str
    start: int
    end: int
    is_formal: bool


def extract_weibo_mapping_from_rich(rich_text: str | None) -> dict[str, str]:
    return {token: html.unescape(url) for token, url in IMG_RE.findall(rich_text or "")}


def parse_emojis(
    text: str, verified_platform: set[str], *, platform_suffix: str | None = None,
) -> list[EmojiMatch]:
    """Return formal Unicode and platform emoji plus unverified bracket candidates."""

    text = text or ""
    brackets = list(BRACKET_RE.finditer(text))
    topic_marker_ends = {
        match.end() - 1 for match in TOPIC_RE.finditer(text)
        if match.group(1).endswith(REDNOTE_TOPIC_MARKER)
        and match.group(1).removesuffix(REDNOTE_TOPIC_MARKER).strip()
    } if REDNOTE_TOPIC_MARKER in text else set()

    def declared(match: re.Match) -> bool:
        raw = match.group()
        return raw in verified_platform or (
            platform_suffix is not None and raw.endswith(platform_suffix + "]")
            and len(raw) > len(platform_suffix) + 2
        )

    matches = [
        EmojiMatch(match.group(), "platform", match.start(), match.end(), True)
        for match in brackets if declared(match)
    ]
    platform_spans = [(item.start, item.end) for item in matches]
    unicode_spans = []
    for match in UNICODE_EMOJI_RE.finditer(text):
        if any(match.start() < end and match.end() > start for start, end in platform_spans):
            continue
        matches.append(EmojiMatch(match.group(), "unicode", match.start(), match.end(), True))
        unicode_spans.append((match.start(), match.end()))
    for match in brackets:
        if declared(match) or match.group() in EXCLUDED_BRACKET_MARKERS:
            continue
        if match.group() == REDNOTE_TOPIC_MARKER and match.end() in topic_marker_ends:
            continue
        if any(match.start() < end and match.end() > start for start, end in unicode_spans):
            continue
        matches.append(EmojiMatch(match.group(), "bracket_candidate", match.start(), match.end(), False))
    return sorted(matches, key=lambda item: (item.start, item.end))


def _visible_neighbor(text: str, index: int, direction: int) -> str:
    i = index
    while 0 <= i < len(text):
        ch = text[i]
        if ch in "\r\n":
            return ""
        if not ch.isspace() and unicodedata.category(ch) != "Cf":
            return ch
        i += direction
    return ""


def occurrence_attributes(
    text: str,
    occurrence: EmojiMatch,
    all_formal: list[EmojiMatch],
) -> dict[str, object]:
    """Calculate the agreed sentence and punctuation position attributes."""

    sentence_index, sentence_start, sentence_end = next(
        (span for span in sentence_spans(text) if span[1] <= occurrence.start < max(span[2], span[1] + 1)),
        (0, 0, len(text)),
    )
    sentence_text = text[sentence_start:sentence_end]
    local_spans = [
        (item.start - sentence_start, item.end - sentence_start)
        for item in all_formal
        if sentence_start <= item.start < sentence_end
    ]
    local_start = occurrence.start - sentence_start
    local_end = occurrence.end - sentence_start
    before_has_text = has_lexical_text(sentence_text[:local_start], [s for s in local_spans if s[1] <= local_start])
    after_spans = [(max(0, s - local_end), max(0, e - local_end)) for s, e in local_spans if s >= local_end]
    after_has_text = has_lexical_text(sentence_text[local_end:], after_spans)
    accompanied = has_lexical_text(sentence_text, local_spans)
    if not before_has_text and not after_has_text:
        sentence_position = "standalone"
    elif not before_has_text:
        sentence_position = "initial"
    elif not after_has_text:
        sentence_position = "final"
    else:
        sentence_position = "medial"
    previous = _visible_neighbor(text, occurrence.start - 1, -1)
    following = _visible_neighbor(text, occurrence.end, 1)
    before_punct = bool(following and following in PUNCTUATION)
    after_punct = bool(previous and previous in PUNCTUATION)
    if before_punct and after_punct:
        punctuation_position = "between"
    elif before_punct:
        punctuation_position = "before"
    elif after_punct:
        punctuation_position = "after"
    else:
        punctuation_position = "none"
    return {
        "sentence_index": sentence_index,
        "sentence_position": sentence_position,
        "punctuation_position": punctuation_position,
        "accompanied_text": accompanied,
    }


def detect_sequences(text: str, formal_matches: list[EmojiMatch]) -> list[dict[str, object]]:
    """Group emoji separated by horizontal whitespace and classify repetition."""

    if not formal_matches:
        return []
    groups: list[list[EmojiMatch]] = [[formal_matches[0]]]
    for item in formal_matches[1:]:
        gap = text[groups[-1][-1].end:item.start]
        if not gap.strip() and "\n" not in gap and "\r" not in gap:
            groups[-1].append(item)
        else:
            groups.append([item])
    result: list[dict[str, object]] = []
    for group in groups:
        forms = [item.raw_form for item in group]
        if len(group) == 1:
            pattern = "single"
        elif len(set(forms)) == 1:
            pattern = "same_repeat"
        else:
            pattern = "cycle_repeat" if _has_repeated_unit(forms) else "mixed_sequence"
        result.append(
            {
                "start": group[0].start,
                "end": group[-1].end,
                "length": len(group),
                "pattern": pattern,
                "forms": forms,
                "classes": [item.emoji_class for item in group],
            }
        )
    return result


def _has_repeated_unit(forms: list[str]) -> bool:
    for width in range(1, len(forms) // 2 + 1):
        if len(forms) % width == 0 and forms == forms[:width] * (len(forms) // width):
            return True
    return False


@lru_cache(maxsize=512)
def image_data_uri(path: str) -> str | None:
    file_path = Path(path)
    if not file_path.is_file():
        return None
    mime = mimetypes.guess_type(file_path.name)[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(file_path.read_bytes()).decode('ascii')}"


def render_platform_html(text: str, image_paths: dict[str, str]) -> str:
    """Render a registered platform emoji as a 1em image followed by its token text."""

    text = text or ""
    output: list[str] = []
    cursor = 0
    for match in BRACKET_RE.finditer(text):
        output.append(html.escape(text[cursor:match.start()]))
        token = match.group()
        uri = image_data_uri(image_paths.get(token, "")) if token in image_paths else None
        if uri:
            output.append(
                f'<span class="wec-inline-emoji"><img src="{uri}" alt="{html.escape(token)}">'
                f'<span>{html.escape(token)}</span></span>'
            )
        else:
            output.append(html.escape(token))
        cursor = match.end()
    output.append(html.escape(text[cursor:]))
    return "".join(output).replace("\n", "<br>")


def _escape_markdown(text: str) -> str:
    for marker in ("\\", "`", "*", "_", "[", "]"):
        text = text.replace(marker, "\\" + marker)
    return text


def render_platform_markdown(text: str, image_paths: dict[str, str]) -> str:
    """Render text for Markdown-capable native controls such as st.button."""

    text = text or ""
    output: list[str] = []
    cursor = 0
    for match in BRACKET_RE.finditer(text):
        output.append(_escape_markdown(text[cursor:match.start()]))
        token = match.group()
        escaped = _escape_markdown(token)
        uri = image_data_uri(image_paths.get(token, "")) if token in image_paths else None
        if uri:
            output.append(f"![{escaped}]({uri}) {escaped}")
        else:
            output.append(escaped)
        cursor = match.end()
    output.append(_escape_markdown(text[cursor:]))
    return "".join(output).replace("\n", "  \n")

