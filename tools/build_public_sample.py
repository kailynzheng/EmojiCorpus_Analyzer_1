"""Build the paired, privacy-screened 200-record public demonstration sample.

The source 5,000-record release is intentionally not part of the public
repository. Pass its local folder with --source-root. The output folder must be
empty so an existing release cannot be overwritten accidentally.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
import shutil
import sys

from PIL import Image
import regex


RELEASE_ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = RELEASE_ROOT / "app"
MASK = "〈＊〉"
DEFAULT_SEED = 20261204
DEFAULT_SIZE = 200


MASK_RULES = (
    (
        "urls",
        regex.compile(
            r"(?i)(?:https?://|www\.|(?:xhslink\.com|t\.cn|weibo\.com|rednote\.com)/)"
            r"[^\s<>\[\]{}（）()，。！？；、“”‘’]+"
        ),
        MASK,
    ),
    ("emails", regex.compile(r"(?i)[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}"), MASK),
    (
        "access_keys",
        regex.compile(r"(?i)(?:xsec_token|access_token|api[_-]?key)\s*[:=]\s*\K[a-z0-9._%+/\-=]+"),
        MASK,
    ),
    (
        "labelled_accounts",
        regex.compile(
            r"(?i)(?:微信号?|wechat\s*id|vx|v信|qq号?|小红书号|微博号|抖音号|账号)"
            r"\s*(?:[:：=]\s*|\s+)\K[a-z0-9][a-z0-9._-]{3,30}"
        ),
        MASK,
    ),
    ("national_id_like", regex.compile(r"(?<![0-9])[0-9]{17}[0-9xX](?![0-9])"), MASK),
    ("bank_card_like", regex.compile(r"(?<![0-9])[0-9](?:[ -]?[0-9]){15,18}(?![0-9])"), MASK),
    ("mobile_phone_like", regex.compile(r"(?<![0-9])(?:\+?86[ -]?)?1[3-9][0-9]{9}(?![0-9])"), MASK),
    (
        "landline_like",
        regex.compile(r"(?<![0-9])(?:0[0-9]{2,3}[-— ]?)?[0-9]{3,4}[-— ][0-9]{7,8}(?![0-9])"),
        MASK,
    ),
    (
        "labelled_phone",
        regex.compile(r"(?i)(?:电话|手机|联系电话|联系方式|tel)\s*[:：=]?\s*\K[+0-9][0-9()（）\-— ]{6,20}"),
        MASK,
    ),
    (
        "labelled_address",
        regex.compile(
            r"(?m)^[ \t]*(?:[📍🚩🏠🏡]\s*)?"
            r"(?:[【\[]?(?:门店|具体|详细|收货|联系)?地址[】\]]?|住址|校址|Add)"
            r"\s*[:：]?\s*\K[^\n]{3,120}"
        ),
        MASK,
    ),
    (
        "location_marker",
        regex.compile(
            r"(?m)^[ \t]*(?:[-.·•]\s*)?(?:📍|🚩)\s*(?:[:：｜|·-]\s*)?"
            r"(?=[^\n]{0,120}(?:省|市|区|县|镇|乡|大道|街道|公路|路|街|巷|弄|"
            r"[0-9]+号|栋|幢|单元|室|层|铺|广场|大厦|中心|公园))"
            r"\K[^\n]{3,120}"
        ),
        MASK,
    ),
    (
        "street_address",
        regex.compile(
            r"[\p{Han}A-Za-z0-9·（）()]{2,30}(?:大道|街道|公路|路|街|巷|弄)(?!口)"
            r"[^\n，。；;!?！？]{0,35}(?:[0-9一二三四五六七八九十百]+号|[0-9]+(?:栋|幢|单元|室|层|铺))"
        ),
        MASK,
    ),
    (
        "mentions",
        regex.compile(r"[@＠][^\s:：，,。！？!?；;（）()【】\[\]<>#]{1,48}"),
        "@用户",
    ),
)


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if set(row) != {"id", "role", "text"} or row["role"] != "post":
                raise ValueError(f"Unexpected public record schema at {path}:{line_number}")
            rows.append(row)
    return rows


def mask_text(text: str, native_forms: set[str], parse_emojis) -> tuple[str, Counter]:
    edits: Counter = Counter()
    for label, pattern, replacement in MASK_RULES:
        def replace(match: regex.Match) -> str:
            retained_emoji = "".join(
                item.raw_form for item in parse_emojis(match.group(), native_forms)
                if item.is_formal
            )
            updated = retained_emoji + replacement if label == "mentions" else replacement + retained_emoji
            if match.group() != updated:
                edits[label] += 1
            return updated

        text = pattern.sub(replace, text)
    return text, edits


def allocate_quotas(strata: dict[int, list[int]], total: int, population: int) -> dict[int, int]:
    exact = {key: total * len(indices) / population for key, indices in strata.items()}
    quotas = {key: math.floor(value) for key, value in exact.items()}
    remaining = total - sum(quotas.values())
    order = sorted(strata, key=lambda key: (-(exact[key] - quotas[key]), key))
    for key in order[:remaining]:
        quotas[key] += 1
    if sum(quotas.values()) != total or any(quotas[key] > len(strata[key]) for key in strata):
        raise RuntimeError("Could not allocate the stratified sample.")
    return quotas


def selected_indices(rows: dict[str, list[dict]], profiles: dict[str, dict], size: int, seed: int) -> tuple[list[int], Counter]:
    sys.path.insert(0, str(APP_ROOT))
    from utils.emoji_parser import parse_emojis

    if len(rows["weibo"]) != len(rows["rednote"]):
        raise ValueError("The paired source files have different lengths.")
    strata: dict[int, list[int]] = defaultdict(list)
    forms = {side: set(profiles[side]["native_emoji"]) for side in ("weibo", "rednote")}
    for index, (weibo, rednote) in enumerate(zip(rows["weibo"], rows["rednote"], strict=True)):
        counts = []
        for side, row in (("weibo", weibo), ("rednote", rednote)):
            matches = parse_emojis(row["text"], forms[side])
            counts.append(sum(match.is_formal for match in matches))
        if counts[0] != counts[1]:
            raise ValueError(f"Pair {index + 1} no longer has equal formal emoji counts.")
        strata[counts[0]].append(index)

    quotas = allocate_quotas(strata, size, len(rows["weibo"]))
    rng = random.Random(seed)
    chosen = sorted(index for key in sorted(strata) for index in rng.sample(strata[key], quotas[key]))
    return chosen, Counter(key for key, indices in strata.items() for _ in range(quotas[key]))


def convert_images(
    source_folder: Path,
    output_folder: Path,
    profile: dict,
    required_forms: set[str],
) -> dict[str, str]:
    mappings = profile.get("native_emoji_images", {})
    output_folder.mkdir(parents=True, exist_ok=True)
    converted: dict[Path, str] = {}
    result: dict[str, str] = {}
    for form in sorted(required_forms):
        relative = mappings.get(form)
        if not relative:
            raise ValueError(f"No image mapping is available for {form}.")
        source = (source_folder / relative).resolve()
        if not source.is_relative_to(source_folder.resolve()) or not source.is_file():
            raise ValueError(f"Invalid image mapping for {form}: {relative}")
        if source not in converted:
            output_name = f"{sha256(source)[:24]}.png"
            target = output_folder / output_name
            with Image.open(source) as image:
                try:
                    image.seek(0)
                except EOFError:
                    pass
                image.convert("RGBA").save(target, format="PNG", optimize=True)
            converted[source] = f"emoji_images/{output_name}"
        result[form] = converted[source]
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=RELEASE_ROOT / "datasets")
    parser.add_argument("--size", type=int, default=DEFAULT_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()

    source_root = args.source_root.expanduser().resolve()
    output = args.output.expanduser().resolve()
    if args.size < 1:
        raise ValueError("Sample size must be positive.")
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise FileExistsError(f"Output folder must be empty: {output}")

    sides = ("weibo", "rednote")
    rows = {side: read_jsonl(source_root / "datasets" / side / "records.jsonl") for side in sides}
    profiles = {side: read_json(source_root / "datasets" / side / "profile.json") for side in sides}
    chosen, sampled_distribution = selected_indices(rows, profiles, args.size, args.seed)

    sys.path.insert(0, str(APP_ROOT))
    from utils.emoji_parser import parse_emojis

    manifest: dict[str, object] = {
        "release": "EmojiCorpus_Analyzer_1 public demonstration sample",
        "release_date": "2026-12-04",
        "sample_size_per_platform": args.size,
        "sampling": {
            "method": "paired proportional stratified random sample by total formal emoji occurrences",
            "seed": args.seed,
            "selected_source_rows_one_based": [index + 1 for index in chosen],
            "sampled_texts_per_occurrence_count": {
                str(key): value for key, value in sorted(sampled_distribution.items())
            },
        },
        "privacy": {
            "replacement": MASK,
            "mention_replacement": "@用户",
            "rules": [label for label, _, _ in MASK_RULES],
        },
        "platforms": {},
    }

    for side in sides:
        side_output = output / side
        side_output.mkdir()
        public_rows = []
        edits: Counter = Counter()
        required_forms: set[str] = set()
        native_forms = set(profiles[side]["native_emoji"])
        for public_number, source_index in enumerate(chosen, 1):
            cleaned, row_edits = mask_text(rows[side][source_index]["text"], native_forms, parse_emojis)
            edits.update(row_edits)
            public_rows.append({"id": f"{side}-{public_number:05d}", "role": "post", "text": cleaned})
            required_forms.update(
                match.raw_form for match in parse_emojis(cleaned, native_forms)
                if match.is_formal and match.emoji_class == "platform"
            )

        records_path = side_output / "records.jsonl"
        with records_path.open("w", encoding="utf-8", newline="\n") as handle:
            for row in public_rows:
                handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")

        image_mapping = convert_images(
            source_root / "datasets" / side,
            side_output / "emoji_images",
            profiles[side],
            required_forms,
        )
        profile = {
            "schema_version": 1,
            "name": f"{profiles[side]['platform_name']} 200-text public demonstration",
            "platform": profiles[side]["platform"],
            "platform_name": profiles[side]["platform_name"],
            "native_emoji": sorted(required_forms),
            "native_emoji_images": image_mapping,
            "synthetic": False,
        }
        profile_path = side_output / "profile.json"
        profile_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        manifest["platforms"][side] = {
            "records": len(public_rows),
            "records_sha256": sha256(records_path),
            "profile_sha256": sha256(profile_path),
            "privacy_edits": dict(sorted(edits.items())),
            "native_emoji_forms": len(required_forms),
            "image_files": len(set(image_mapping.values())),
            "image_format": "PNG",
        }

    manifest_path = output / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(manifest["platforms"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
