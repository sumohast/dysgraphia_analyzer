import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.effectiveness import effectiveness, practice_series, target_word_stats  # noqa: E402
from core.error_analyzer import classify_pair  # noqa: E402
from core.storage import Storage  # noqa: E402


def free(day, words, n_target, n_other=0):
    errs = [{"written": "ص", "correct": "س", "confusion": "ص>س"} for _ in range(n_target)]
    errs += [{"written": "x", "correct": "ا", "confusion": None} for _ in range(n_other)]
    return {"created_at": f"2026-12-{day:02d}T10:00:00", "words": words, "errors": errs}


def prac(day, t_err, opps):
    return {"created_at": f"2026-12-{day:02d}T12:00:00", "error_rate": 0.2,
            "meta": {"letters": ["س", "ص"], "pairs": ["ص>س"], "target_errors": t_err, "target_opportunities": opps}}


def test_no_practice_and_caveats_always_present():
    r = effectiveness([free(1, 10, 2)], [])
    assert r["status"] == "no_practice" and len(r["caveats"]) >= 4
    assert any("بازگشت به میانگین" in c for c in r["caveats"])


def test_insufficient_when_few_sessions_around_first_practice():
    r = effectiveness([free(1, 10, 3), free(5, 10, 1)], [prac(3, 2, 5)])
    assert r["status"] == "insufficient" and r["counts"] == {"before": 1, "after": 1, "needed": 2}


def test_before_after_decrease():
    sessions = [free(1, 20, 6, 2), free(2, 20, 4, 2), free(10, 20, 1, 2), free(11, 20, 1, 2)]
    r = effectiveness(sessions, [prac(5, 3, 6)])
    assert r["status"] == "ok"
    assert r["before"]["target_per100"] == 25.0 and r["after"]["target_per100"] == 5.0
    assert r["target_change"] == {"pct": -80, "direction": "down"}
    assert r["other_change"]["direction"] == "flat"   # خطاهای غیرهدف تغییری نکرده
    assert r["before"]["sessions"] == 2 and r["after"]["sessions"] == 2


def test_small_change_is_flat():
    sessions = [free(1, 20, 4), free(2, 20, 4), free(10, 20, 4), free(11, 20, 3)]
    assert effectiveness(sessions, [prac(5, 3, 6)])["target_change"]["direction"] == "flat"


def test_practice_trend_needs_three_sessions():
    s = [free(1, 20, 4), free(2, 20, 4), free(20, 20, 1), free(21, 20, 1)]
    assert effectiveness(s, [prac(5, 4, 5), prac(6, 3, 5)])["practice_trend"] is None
    r = effectiveness(s, [prac(5, 4, 5), prac(6, 3, 5), prac(7, 1, 5)])
    assert r["practice_trend"]["direction"] == "down" and r["practice_trend"]["n"] == 3


def test_practice_series_skips_tiny_opportunity_counts():
    assert practice_series([prac(1, 1, 2)])[0]["target_error_rate"] is None
    assert practice_series([prac(1, 1, 4)])[0]["target_error_rate"] == 0.25


def test_target_word_stats():
    recs = [classify_pair("صه", "سه"), classify_pair("کتب", "کتاب")]
    errs, opps = target_word_stats(recs, ["سه", "سیب", "کتاب", "گل"], ["س", "ص"])
    assert (errs, opps) == (1, 2)


def test_storage_kinds_are_separate():
    with tempfile.TemporaryDirectory() as d:
        st = Storage(Path(d) / "k.db")
        a = st.save_session("s", {"words": 5})
        b = st.save_session("s", {"words": 5, "meta": {"letters": ["س"]}}, kind="practice")
        c = st.save_session("s", {"words": 5}, kind="practice")
        assert (a["number"], b["number"], c["number"]) == (1, 1, 2)
        assert len(st.list_sessions("s")) == 1                         # پیش‌فرض: فقط آزاد
        assert len(st.list_sessions("s", kind="practice")) == 2
        assert len(st.list_sessions("s", kind="all")) == 3
        assert st.list_sessions("s", kind="practice")[0]["meta"] == {"letters": ["س"]}
        try:
            st.save_session("s", {}, kind="bogus"); assert False
        except ValueError:
            pass
        assert st.delete_student("s") == 3
