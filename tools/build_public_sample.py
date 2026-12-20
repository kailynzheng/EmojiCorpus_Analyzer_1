"""Build the paired, privacy-screened 200-record public demonstration sample.

The input root contains a datasets/ directory. Use --rescreen to retain the
exact published sample, with no new sampling or image conversion. Only write
to a fresh directory. Review the result before publishing it.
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
from datetime import date
import unicodedata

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



# Each protected code point takes one position in the detection view.
# Digits in keycaps and text in native emoji must never be redacted.
EMOJI_SLOT = "\ufffc"
MASK_CHARS = ("X", "×", "＊", "\U00010101")
DIGIT_GAP = r"[\h\p{Cf}\ufffc·._()\-–—]*+"
CONTACT = r"(?:微信(?:订购|联系)?号?|微讯|微芯|[v薇]信|vx|wx|wechat(?:\h*id)?|qq号?|小红书号|微博号|抖音号|用户名|账号|用户id|uid)"
CONTACT_RUN = (rf"(?<!\d)(?!(?:\d{{1,3}}[- ])?20\d{{2}}[./-]\d{{1,2}}[./-]\d{{1,2}}(?!\d))"
               rf"\d(?:{DIGIT_GAP}\d){{9,18}}(?!\d)")

# Match labels, never the actual values found in a particular release.
EXTRA_RULES = (
    ("split_number", regex.compile(CONTACT_RUN)),
    ("split_account", regex.compile(
        rf"(?i){CONTACT}\h*[:=]?\h*\K(?=[a-z0-9])(?=[a-z0-9._\-\ufffc]{{4,}})"
        r"[a-z0-9][a-z0-9._\-\ufffc]{3,}"
    )),
    ("contact_handle", regex.compile(
        rf"(?i){CONTACT}[^\r\n]{{0,40}}?{CONTACT_RUN}"
        r"[\h,/:|\ufffc]+\K[a-z][a-z0-9._\-]{3,}"
    )),
    ("other_links", regex.compile(
        r"(?i)(?:xhslink\.com|xiaohongshu\.com|weibo\.(?:com|cn)|rednote\.com|t\.cn)/[a-z0-9_?&=%./+\-]+"
    )),
    ("address_field", regex.compile(
        r"(?:地址|住址|位置|校址|收货地)[】\]]?\h*:\h*\K(?!〈\*〉)[^\r\n#]{3,120}"
    )),
    ("unit_number", regex.compile(
        r"(?im)^\h*\K[a-z]?\d{2,6}[a-z]?(?:号铺|铺|室|号房|号档口)(?=\h|$)"
    )),
    ("source_credit", regex.compile(r"(?im)来源:\h*[^|\r\n]{1,20}\|\h*\K[^\r\n|,。]{2,30}")),
    ("named_channel", regex.compile(r"(?i)详见\K\p{Han}{2,16}\([a-z][a-z0-9_\-]{4,30}\)")),
    ("platform_search", regex.compile(
        r"(?i)(?:github|微博|小红书|抖音|公众号)(?:上)?搜(?:索)?\h*[:=]?\h*\K[a-z0-9][a-z0-9_.\-]{2,}"
    )),
    ("creator_list", regex.compile(r"(?:推荐[^\r\n:]{0,12})?博主:\h*\K[^\r\n#]{2,120}")),
    ("account_tag", regex.compile(r"#\K(?=[a-zA-Z0-9_\-]*\d)[a-zA-Z0-9_\-]{3,25}(?=的[\p{Han}]{2,8})")),
    ("profile_tag", regex.compile(r"(?i)(?<=\|)[a-z]{3,}(?=摄影\|)|(?<=\|)[a-z][a-z0-9_.\-]*\.[a-z]{2,}(?=\|)")),
    ("self_intro", regex.compile(
        r"(?:我是|我叫|叫我)\K(?:\p{Han}{2,4}[A-Za-z]{2,18}(?=[,。! ]|$)"
        r"|\p{Han}{2,4}(?=,(?:是一位|全网|今年|一名))|[a-zA-Z][a-zA-Z0-9_.\-]{2,}(?=,))"
    )),
    ("child_alias", regex.compile(r"(?<![a-zA-Z])[a-zA-Z]{3,15}(?=就说|接着说)")),
)

# A byline or self-introduction can recur later without an @ sign.
# Restrict propagation to exact repetitions within the same text.
ALIAS_CUES = (
    regex.compile(r"我是深耕[^\r\n,]{1,16}的\K(\p{Han})\1(?=\ufffc|[,!])"),
    regex.compile(r"有人问\K(\p{Han})\1(?=学)"),
    regex.compile(r"超人\K\p{Han}妈(?=[!。\s])"),
    regex.compile(r"(?m)^(\p{Han})\1(?=在最近的咨询中)"),
    regex.compile(r"【\K\p{Han}{2,3}(?=讲绘本】)"),
)


def emoji_signature(text: str, native_forms: set[str], parse_emojis) -> list[tuple]:
    return [(m.emoji_class, m.raw_form, m.start, m.end)
            for m in parse_emojis(text, native_forms) if m.is_formal]


def mask_text(text: str, native_forms: set[str], parse_emojis) -> tuple[str, Counter]:
    """Mask in place in a copy. Never normalize the released text or move emoji."""
    signature = emoji_signature(text, native_forms, parse_emojis)
    protected = {i for _, _, lo, hi in signature for i in range(lo, hi)}
    def fold(ch: str) -> str:
        folded = unicodedata.normalize("NFKC", ch)
        return folded if len(folded) == 1 else ch

    view = "".join(EMOJI_SLOT if i in protected else fold(ch) for i, ch in enumerate(text))
    chars = list(text)
    edits = Counter()

    def cover(label: str, start: int, end: int) -> None:
        change = False
        for i in range(start, end):
            ch = text[i]
            if i in protected or ch.isspace() or ch in "。！？!?；;…":
                continue
            masked = MASK_CHARS[len(ch.encode("utf-8")) - 1]
            if chars[i] != masked:
                chars[i] = masked
                change = True
        if change:
            edits[label] += 1

    for label, pattern, _ in MASK_RULES:
        for match in pattern.finditer(text):
            if match.group() != "@用户" and not match.group().startswith(MASK):
                cover(label, *match.span())
    for label, pattern in EXTRA_RULES:
        for match in pattern.finditer(view):
            cover(label, *match.span())
    for cue in ALIAS_CUES:
        for match in cue.finditer(view):
            for occurrence in regex.finditer(regex.escape(match.group()), view):
                cover("contextual_alias", *occurrence.span())

    cleaned = "".join(chars)
    if emoji_signature(cleaned, native_forms, parse_emojis) != signature:
        raise ValueError("Redaction would change an emoji or its position")
    return cleaned, edits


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


def screen_metadata() -> dict:
    return {
        "mask_by_utf8_width": list(MASK_CHARS),
        "legacy_markers": [MASK, "@用户"],
        "rules": [label for label, _, _ in MASK_RULES] +
                 [label for label, _ in EXTRA_RULES] + ["contextual_alias"],
    }


def emoji_digest(rows: list[dict], forms: set[str], parse_emojis) -> str:
    signatures = [emoji_signature(row["text"], forms, parse_emojis) for row in rows]
    data = json.dumps(signatures, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=RELEASE_ROOT / "datasets")
    parser.add_argument("--size", type=int, default=DEFAULT_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--rescreen", action="store_true",
                        help="Screen a previously released sample in its current order")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today(),
                        help="Review or release date in YYYY-MM-DD format")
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
    if args.rescreen:
        previous = read_json(source_root / "datasets" / "manifest.json")
        if any(len(rs) != args.size for rs in rows.values()):
            raise ValueError("Cannot resize a sample during a privacy review")
        for side in sides:
            folder = source_root / "datasets" / side
            info = previous["platforms"][side]
            if (sha256(folder / "records.jsonl") != info["records_sha256"]
                    or sha256(folder / "profile.json") != info["profile_sha256"]):
                raise ValueError(f"Unexpected input checksum for {side}")
            if any(r["id"] != f"{side}-{n:05d}" for n, r in enumerate(rows[side], 1)):
                raise ValueError(f"Invalid public identifiers for {side}")
        chosen = list(range(args.size))
        # Copy aggregate information only. Do not publish a source-to-sample map.
        sampling = {k: previous["sampling"][k] for k in
                    ("method", "seed", "sampled_texts_per_occurrence_count")}
    else:
        chosen, sampled_distribution = selected_indices(rows, profiles, args.size, args.seed)
        sampling = {
            "method": "paired proportional stratified random sample by total formal emoji occurrences",
            "seed": args.seed,
            "sampled_texts_per_occurrence_count": {
                str(key): value for key, value in sorted(sampled_distribution.items())
            },
        }

    sys.path.insert(0, str(APP_ROOT))
    from utils.emoji_parser import parse_emojis

    manifest: dict[str, object] = {
        "release": "EmojiCorpus_Analyzer_1 public demonstration sample",
        "release_date": previous["release_date"] if args.rescreen else args.date.isoformat(),
        "privacy_review_date": args.date.isoformat(),
        "sample_size_per_platform": args.size,
        "sampling": sampling,
        "privacy": screen_metadata(),
        "platforms": {},
    }

    for side in sides:
        side_output = output / side
        side_output.mkdir()
        public_rows = []
        edits: Counter = Counter()
        changed_records = 0
        required_forms: set[str] = set()
        native_forms = set(profiles[side]["native_emoji"])
        for public_number, source_index in enumerate(chosen, 1):
            cleaned, row_edits = mask_text(rows[side][source_index]["text"], native_forms, parse_emojis)
            changed_records += int(bool(row_edits))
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

        if args.rescreen:
            source = source_root / "datasets" / side
            profile_path = side_output / "profile.json"
            shutil.copyfile(source / "profile.json", profile_path)
            image_mapping = profiles[side]["native_emoji_images"]
            if set(image_mapping) != required_forms:
                raise ValueError(f"Unexpected platform emoji inventory for {side}")
            for relative in set(image_mapping.values()):
                if not regex.fullmatch(r"emoji_images/[0-9a-f]{24}\.png", relative):
                    raise ValueError("Unexpected image path")
                (side_output / "emoji_images").mkdir(exist_ok=True)
                shutil.copyfile(source / relative, side_output / relative)
        else:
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
            "records_masked_this_pass": changed_records,
            "emoji_spans_sha256": emoji_digest(public_rows, native_forms, parse_emojis),
            "native_emoji_forms": len(required_forms),
            "image_files": len(set(image_mapping.values())),
            "image_format": "PNG",
        }

        if args.rescreen:
            prior = previous["platforms"][side]
            totals = Counter(prior.get("previous_privacy_edits", {}))
            totals.update(prior.get("privacy_edits", {}))
            manifest["platforms"][side]["previous_privacy_edits"] = dict(totals)

    manifest_path = output / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(manifest["platforms"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
