"""Verify public records, privacy patterns, profiles, PNG assets, and checksums."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

from PIL import Image
import regex


ROOT = Path(__file__).resolve().parents[1]
DATASETS = ROOT / "datasets"
APP = ROOT / "app"
SIDES = ("weibo", "rednote")
EXPECTED_RECORDS = 200

HIGH_CONFIDENCE_PRIVATE = {
    "url": regex.compile(r"(?i)(?:https?://|www\.)[^\s<>]+"),
    "email": regex.compile(r"(?i)[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}"),
    "mobile": regex.compile(r"(?<![0-9])(?:\+?86[ -]?)?1[3-9][0-9]{9}(?![0-9])"),
    "landline": regex.compile(r"(?<![0-9])(?:0[0-9]{2,3}[-— ]?)?[0-9]{3,4}[-— ][0-9]{7,8}(?![0-9])"),
    "national_id": regex.compile(r"(?<![0-9])[0-9]{17}[0-9xX](?![0-9])"),
    "long_number": regex.compile(r"(?<![0-9])[0-9]{12,19}(?![0-9])"),
    "street_address": regex.compile(
        r"[\p{Han}A-Za-z0-9·（）()]{2,30}(?:大道|街道|公路|路|街|巷|弄)(?!口)"
        r"[^\n，。；;!?！？]{0,35}(?:[0-9一二三四五六七八九十百]+号|[0-9]+(?:栋|幢|单元|室|层|铺))"
    ),
}
MENTION = regex.compile(r"[@＠][^\s:：，,。！？!?；;（）()【】\[\]<>#]{1,48}")


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read_rows(path: Path, side: str) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == EXPECTED_RECORDS, (path, len(rows))
    for number, row in enumerate(rows, 1):
        assert set(row) == {"id", "role", "text"}, (path, number)
        assert row["id"] == f"{side}-{number:05d}", row["id"]
        assert row["role"] == "post" and isinstance(row["text"], str) and row["text"].strip()
        for label, pattern in HIGH_CONFIDENCE_PRIVATE.items():
            assert not pattern.search(row["text"]), (path, number, label)
        assert all(match.group() == "@用户" for match in MENTION.finditer(row["text"])), (path, number, "mention")
    return rows


def verify_profile(path: Path, manifest: dict) -> dict:
    profile = json.loads(path.read_text(encoding="utf-8"))
    assert profile["schema_version"] == 1
    assert profile["synthetic"] is False
    assert set(profile["native_emoji_images"]).issubset(profile["native_emoji"])
    image_root = path.parent / "emoji_images"
    mapped_files = set()
    for relative in profile["native_emoji_images"].values():
        image = (path.parent / relative).resolve()
        assert image.is_relative_to(image_root.resolve())
        assert image.is_file() and image.suffix.lower() == ".png", image
        with Image.open(image) as opened:
            assert opened.format == "PNG", image
            opened.verify()
        mapped_files.add(image)
    actual_files = set(image_root.glob("*"))
    assert actual_files == mapped_files
    assert len(actual_files) == manifest["image_files"]
    return profile


def main() -> None:
    manifest = json.loads((DATASETS / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["sample_size_per_platform"] == EXPECTED_RECORDS
    assert len(manifest["sampling"]["selected_source_rows_one_based"]) == EXPECTED_RECORDS

    rows = {}
    profiles = {}
    for side in SIDES:
        records_path = DATASETS / side / "records.jsonl"
        profile_path = DATASETS / side / "profile.json"
        side_manifest = manifest["platforms"][side]
        assert sha256(records_path) == side_manifest["records_sha256"]
        assert sha256(profile_path) == side_manifest["profile_sha256"]
        rows[side] = read_rows(records_path, side)
        profiles[side] = verify_profile(profile_path, side_manifest)

    sys.path.insert(0, str(APP))
    from utils.emoji_parser import parse_emojis

    inventories = {side: set(profiles[side]["native_emoji"]) for side in SIDES}
    for position, pair in enumerate(zip(rows["weibo"], rows["rednote"], strict=True), 1):
        counts = [
            sum(match.is_formal for match in parse_emojis(row["text"], inventories[side]))
            for side, row in zip(SIDES, pair, strict=True)
        ]
        assert counts[0] == counts[1], (position, counts)

    print("Verified 200 paired records per platform, privacy patterns, checksums, profiles, and PNG assets.")


if __name__ == "__main__":
    main()
