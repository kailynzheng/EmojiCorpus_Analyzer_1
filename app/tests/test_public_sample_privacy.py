"""Release checks use invented strings and never print the contents of a corpus row."""

import json
from pathlib import Path
import sys

import pytest

from utils.emoji_parser import parse_emojis

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from build_public_sample import mask_text
from verify_release import check_text, positions, read_rows, unique_object, verify


def test_published_sample():
    verify(ROOT / "datasets")


def test_split_contact_is_masked_without_moving_emoji():
    forms = {"[示例R]"}
    text = "测试微信订购号 000[示例R]555👩🏽‍💻0100 example_user\n结束🏁"
    with pytest.raises(ValueError):
        check_text(text, forms, "synthetic")
    result, _ = mask_text(text, forms, parse_emojis)
    assert result == "测试微信订购号 XXX[示例R]XXX👩🏽‍💻XXXX XXXXXXXXXXXX\n结束🏁"
    assert positions(text, forms) == positions(result, forms)
    check_text(result, forms, "synthetic")


@pytest.mark.parametrize(("text", "sensitive"), [
    ("示例：微信号：test[例R]user_00", "user_00"),
    ("示例：电话 ０００ ５５５-０１００", "０１００"),
    ("我是示例Demo，未来的读者[例R]", "示例Demo"),
    ("来源：示例 | 样本名字", "样本名字"),
    ("🚇地址：示例广场东侧\n\nA0000铺", "示例广场"),
    ("#demo00的测试记录", "demo00"),
    ("GitHub上搜test_user00", "test_user00"),
    ("请见 https://example.invalid/abc 👍🏻", "example.invalid"),
])
def test_additional_masks_are_stable(text, sensitive):
    forms = {"[例R]"}
    result, edits = mask_text(text, forms, parse_emojis)
    assert edits and sensitive not in result
    assert len(result) == len(text) and len(result.encode()) == len(text.encode())
    assert parse_emojis(result, forms) == parse_emojis(text, forms)
    assert mask_text(result, forms, parse_emojis)[0] == result
    check_text(result, forms, "synthetic")


def test_keep_ordinary_dates_and_release_markers():
    text = "打卡 15-2025.10.01\n课程 10:00–17:30\n📍地址：〈＊〉\n@用户 #ABC的日常 🇨🇳 1️⃣"
    assert mask_text(text, set(), parse_emojis)[0] == text
    check_text(text, set(), "synthetic")


def test_reject_duplicate_keys_and_extra_fields(tmp_path):
    with pytest.raises(ValueError):
        json.loads('{"id": 0, "id": 1}', object_pairs_hook=unique_object)
    path = tmp_path / "sample.jsonl"
    rows = [dict(id=f"weibo-{n:05d}", text="demo", role="post") for n in range(1, 201)]
    rows[-1]["user_id"] = "synthetic"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    with pytest.raises(ValueError, match="weibo-00200"):
        read_rows(path, "weibo")
