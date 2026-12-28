import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.exercise_service import (  # noqa: E402
    build_generation_prompt, extract_sentences, validate_generated,
)
from core.targets import build_targets  # noqa: E402


def summary(**kw):
    base = {"session_count": 3, "patterns": {"confusions": [], "words": []}, "key_totals": {}}
    base.update(kw)
    return base


def test_targets_insufficient():
    assert build_targets(summary(session_count=1))["sufficient"] is False
    assert build_targets(summary())["sufficient"] is False  # الگویی ندارد


def test_targets_from_confusion_and_words():
    t = build_targets(summary(patterns={
        "confusions": [{"pattern": "ص>س", "written": "ص", "correct": "س", "sessions": 3, "count": 5}],
        "words": [{"written": "مدرصه", "correct": "مدرسه", "sessions": 2, "count": 2}]}))
    assert t["sufficient"] and t["letters"] == ["س", "ص"] and t["pairs"] == [["ص", "س"]]
    assert t["words"] == ["مدرسه"] and "3 جلسه" in t["reasons"][0]["text"].replace("۳", "3")


def test_targets_weak_keys_respect_minimum_and_rate():
    keys = {"KeyW": {"n": 10, "fixed": 5},      # ص، ۵۰٪ -> ضعیف
            "KeyA": {"n": 3, "fixed": 3},       # نمونهٔ کم -> نادیده
            "KeyS": {"n": 20, "fixed": 1}}      # نرخ کم -> نادیده
    t = build_targets(summary(key_totals=keys))
    assert t["letters"] == ["ص"] and t["reasons"][0]["kind"] == "weak_key"


def test_targets_cap_letters_and_ignore_non_letters():
    conf = [{"pattern": f"{a}>{b}", "written": a, "correct": b, "sessions": 2, "count": 2}
            for a, b in [("ص", "س"), ("ث", "ز"), ("ذ", "د"), ("1", "ا")]]
    t = build_targets(summary(patterns={"confusions": conf, "words": []}))
    assert len(t["letters"]) <= 5 and "1" not in t["letters"]


SOURCES = {"a.md": """# عنوان
- ساعت سه بعد از ظهر به مدرسه رفتیم.
1. سه سیب سرخ روی صندلی بود
این یک جمله با English است.
کوتاه.
```
کد نباید خوانده شود سه سه سه.
```
| جدول | سه |
""", "b.txt": "من به مدرسه رفتم. سه سیب سرخ روی صندلی بود. گل قشنگ بود."}


def test_extract_sentences_filters_and_ranks():
    r = extract_sentences(SOURCES, ["س", "ص"], pairs=[["ص", "س"]], words=["مدرسه"], limit=5)
    texts = [x["text"] for x in r]
    assert "سه سیب سرخ روی صندلی بود" in texts and texts.count("سه سیب سرخ روی صندلی بود") == 1  # بدون تکرار
    assert not any("English" in t or "کد نباید" in t for t in texts)
    assert "گل قشنگ بود" not in texts            # حرف هدف ندارد
    assert all(x["generated"] is False and x["source"] in SOURCES for x in r)
    assert r[0]["score"] >= r[-1]["score"]


def test_extract_prefers_pair_and_respects_limit():
    r = extract_sentences(SOURCES, ["س", "ص"], pairs=[["ص", "س"]], limit=1)
    assert len(r) == 1 and {"س", "ص"} <= set(r[0]["text"])


def test_validate_generated():
    ok, rej = validate_generated([
        "سه سیب سرخ روی صندلی بود.", "سه سیب سرخ روی صندلی بود",   # تکراری
        "گل قشنگ بود", "hello world سه", "سه", "۳ سیب سرخ داریم", "ساعت سه صبح بود،"],
        ["س", "ص"])
    assert [x["text"] for x in ok] == ["سه سیب سرخ روی صندلی بود", "ساعت سه صبح بود"]
    assert all(x["generated"] for x in ok) and len(rej) == 5


def test_generation_prompt_mentions_targets():
    p = build_generation_prompt(["س", "ص"], [["ص", "س"]], 5)
    assert "س، ص" in p and "«ص» و «س»" in p


def test_generated_requires_two_target_occurrences():
    ok, rejected = validate_generated(["من به خانه رفتم", "سه سیب روی میز بود"], ["س"])
    assert [s["text"] for s in ok] == ["سه سیب روی میز بود"]
    assert len(rejected) == 1
