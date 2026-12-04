"""Privacy-preserving display transforms.

The source databases are never modified. These functions create derived display
text only; the public database contains no source identifiers.
"""

from __future__ import annotations

import re


MENTION_RE = re.compile(r"@[^\s:：，,。！？!?；;（）()【】\[\]<>#]+")


def sanitize_mentions(text: str | None) -> str:
    """Replace visible @handles while preserving the mention boundary."""

    if not text:
        return ""
    return MENTION_RE.sub("@用户", text)


def safe_wec_id(prefix: str, number: int, width: int = 7) -> str:
    """Return a stable local corpus identifier with no source ID material."""

    return f"WEC-{prefix}-{number:0{width}d}"

