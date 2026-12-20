"""Verify public records, privacy patterns, profiles, PNG assets, and checksums."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import unicodedata

from PIL import Image
import regex

from build_public_sample import emoji_digest, mask_text, screen_metadata, sha256


ROOT = Path(__file__).resolve().parents[1]
DATASETS = ROOT / "datasets"
APP = ROOT / "app"
sys.path.insert(0, str(APP))
from utils.emoji_parser import detect_sequences, occurrence_attributes, parse_emojis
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



SEPARATED_NUMBER = regex.compile(r"(?<!\d)\d(?:[\p{Cf}\h()_-]*\d){9,18}(?!\d)")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def unique_object(pairs: list[tuple]) -> dict:
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON key")
    return result


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)


def read_rows(path: Path, side: str) -> list[dict]:
    rows = [json.loads(s, object_pairs_hook=unique_object)
            for s in path.read_text(encoding="utf-8").splitlines() if s.strip()]
    require(len(rows) == EXPECTED_RECORDS, f"{side}: unexpected record count")
    for n, row in enumerate(rows, 1):
        ref = f"{side}-{n:05d}"
        require(set(row) == {"id", "role", "text"} and row["id"] == ref
                and row["role"] == "post" and isinstance(row["text"], str)
                and bool(row["text"].strip()), f"{ref}: incorrect record schema or ID")
    return rows


def check_text(text: str, forms: set[str], ref: str) -> None:
    for name, pattern in HIGH_CONFIDENCE_PRIVATE.items():
        require(not pattern.search(text), f"{ref}: possible {name}")
    mentions = list(MENTION.finditer(text))
    require(all(m.group() == "@用户" for m in mentions)
            and len(mentions) == text.count("@") + text.count("＠"),
            f"{ref}: unchecked mention")
    # Independent check across emoji boundaries, including non-ASCII digits.
    pieces, offset = [], 0
    for item in parse_emojis(text, forms):
        if item.is_formal:
            pieces.append(text[offset:item.start])
            offset = item.end
    pieces.append(text[offset:])
    joined = unicodedata.normalize("NFKC", "".join(pieces))
    require(not SEPARATED_NUMBER.search(joined), f"{ref}: possible split number")
    cleaned, edits = mask_text(text, forms, parse_emojis)
    require(cleaned == text, f"{ref}: unresolved masking rules {sorted(edits)}")


def verify_profile(path: Path, info: dict) -> set[str]:
    profile = load(path)
    require(set(profile) == {"schema_version", "name", "platform", "platform_name",
                             "native_emoji", "native_emoji_images", "synthetic"}
            and profile["schema_version"] == 1 and profile["synthetic"] is False,
            "Unexpected platform profile")
    forms = set(profile["native_emoji"])
    mapping = profile["native_emoji_images"]
    require(set(mapping) == forms and len(forms) == info["native_emoji_forms"]
            == len(profile["native_emoji"]), "Invalid emoji mapping")
    image_root = (path.parent / "emoji_images").resolve()
    mapped_files = set()
    for relative in set(mapping.values()):
        image = (path.parent / relative).resolve()
        require(bool(regex.fullmatch(r"emoji_images/[a-f0-9]{24}\.png", relative))
                and image.parent == image_root and image.is_file(), "Unexpected asset path")
        with Image.open(image) as opened:
            require(opened.format == info["image_format"] == "PNG", "Expected PNG")
            opened.verify()
        mapped_files.add(image)
    require(mapped_files == set(image_root.iterdir())
            and len(mapped_files) == info["image_files"], "Asset inventory mismatch")
    return forms


def positions(text: str, forms: set[str]) -> tuple:
    tokens = parse_emojis(text, forms)
    formal = [token for token in tokens if token.is_formal]
    return (tokens, [occurrence_attributes(text, m, formal) for m in formal],
            detect_sequences(text, formal))


def verify(folder: Path, baseline: Path | None = None) -> None:
    manifest = load(folder / "manifest.json")
    require(set(manifest) == {"release", "release_date", "privacy_review_date",
                              "sample_size_per_platform", "sampling", "privacy", "platforms"}
            and set(manifest["sampling"]) == {"method", "seed", "sampled_texts_per_occurrence_count"}
            and set(manifest["platforms"]) == set(SIDES)
            and manifest["sample_size_per_platform"] == EXPECTED_RECORDS
            and manifest["privacy"] == screen_metadata(), "Unexpected public manifest")

    counts = {}
    for side in SIDES:
        data_path = folder / side / "records.jsonl"
        profile_path = folder / side / "profile.json"
        info = manifest["platforms"][side]
        fields = {"records", "records_sha256", "profile_sha256", "privacy_edits",
                  "records_masked_this_pass", "emoji_spans_sha256", "native_emoji_forms",
                  "image_files", "image_format"}
        require(set(info) in (fields, fields | {"previous_privacy_edits"})
                and info["records"] == EXPECTED_RECORDS, f"{side}: unexpected metadata")
        for key in ("privacy_edits", "previous_privacy_edits"):
            require(all(label in manifest["privacy"]["rules"] and type(n) is int and n >= 0
                        for label, n in info.get(key, {}).items()), f"{side}: invalid edit totals")
        require(sha256(data_path) == info["records_sha256"]
                and sha256(profile_path) == info["profile_sha256"], f"{side}: checksum mismatch")
        rows = read_rows(data_path, side)
        forms = verify_profile(profile_path, info)
        require(emoji_digest(rows, forms, parse_emojis) == info["emoji_spans_sha256"],
                f"{side}: emoji forms or offsets changed")
        counts[side] = []
        seen = set()
        for row in rows:
            check_text(row["text"], forms, row["id"])
            tokens = parse_emojis(row["text"], forms)
            counts[side].append(sum(m.is_formal for m in tokens))
            seen.update(m.raw_form for m in tokens if m.emoji_class == "platform")
        require(seen == forms, f"{side}: inconsistent platform emoji inventory")

        if baseline is not None:
            original = read_rows(baseline / side / "records.jsonl", side)
            require(sha256(baseline / side / "profile.json") == info["profile_sha256"],
                    f"{side}: baseline profile changed")
            edits = Counter()
            changed = 0
            for old, new in zip(original, rows, strict=True):
                a, b, ref = old["text"], new["text"], new["id"]
                expected, hits = mask_text(a, forms, parse_emojis)
                require(b == expected and len(a) == len(b)
                        and len(a.encode()) == len(b.encode()), f"{ref}: unexpected text edit")
                require(positions(a, forms) == positions(b, forms), f"{ref}: emoji context changed")
                edits.update(hits)
                changed += a != b
            require(edits == info["privacy_edits"] and changed == info["records_masked_this_pass"],
                    f"{side}: incorrect masking totals")

    require(counts["weibo"] == counts["rednote"], "Pairwise emoji counts differ")
    histogram = {str(k): v for k, v in Counter(counts["weibo"]).items()}
    require(histogram == manifest["sampling"]["sampled_texts_per_occurrence_count"],
            "Incorrect sampling distribution")
    print(f"Verified {EXPECTED_RECORDS} pairs, {sum(counts['weibo'])} formal emoji per platform.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datasets", type=Path, default=DATASETS)
    parser.add_argument("--baseline", type=Path, help="Earlier datasets directory for comparison")
    args = parser.parse_args()
    verify(args.datasets, args.baseline)
