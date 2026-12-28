import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.analytics import progress, recurring_patterns, summarize_student, type_distribution  # noqa: E402
from core.analytics import build_session_record  # noqa: E402
from core.storage import Storage, clean_student_code  # noqa: E402


def S(**kw):
    base = {"wpm": None, "active_wpm": None, "error_rate": None, "correction_rate": None,
            "paste": False, "by_type": {}, "errors": []}
    base.update(kw)
    return base


def test_progress_insufficient():
    p = progress([S(error_rate=0.3), S(error_rate=0.2)])
    assert p["error_rate"]["assessment"] == "insufficient"


def test_progress_improving_and_worsening():
    p = progress([S(error_rate=r, wpm=w) for r, w in [(0.4, 5), (0.3, 6), (0.2, 8), (0.1, 9)]])
    assert p["error_rate"]["assessment"] == "improving" and p["error_rate"]["direction"] == "down"
    assert p["wpm"]["assessment"] == "improving" and p["wpm"]["direction"] == "up"
    p = progress([S(error_rate=r) for r in [0.1, 0.2, 0.3, 0.4]])
    assert p["error_rate"]["assessment"] == "worsening"


def test_correction_rate_is_neutral():
    p = progress([S(correction_rate=r) for r in [0.1, 0.2, 0.3, 0.4]])
    assert p["correction_rate"]["assessment"] == "increasing"
    p = progress([S(correction_rate=r) for r in [0.4, 0.3, 0.2, 0.1]])
    assert p["correction_rate"]["assessment"] == "decreasing"


def test_progress_stable_and_paste_excluded():
    p = progress([S(error_rate=0.30), S(error_rate=0.31), S(error_rate=0.29)])
    assert p["error_rate"]["assessment"] == "stable"
    p = progress([S(wpm=5), S(wpm=6), S(wpm=100, paste=True), S(wpm=7)])
    assert p["wpm"]["n"] == 3 and p["wpm"]["last"] == 7


def test_recurring_patterns():
    e1 = {"written": "مدرصه", "correct": "مدرسه", "confusion": "ص>س"}
    e2 = {"written": "صبز", "correct": "سبز", "confusion": "ص>س"}
    e3 = {"written": "کتب", "correct": "کتاب", "confusion": None}
    sessions = [S(errors=[e1, e3]), S(errors=[e1, e2]), S(errors=[e3])]
    r = recurring_patterns(sessions)
    assert r["confusions"][0]["pattern"] == "ص>س" and r["confusions"][0]["sessions"] == 2
    assert r["confusions"][0]["count"] == 3
    words = {(w["written"], w["correct"]) for w in r["words"]}
    assert words == {("مدرصه", "مدرسه"), ("کتب", "کتاب")}  # صبز فقط یک جلسه


def test_type_distribution():
    d = type_distribution([S(by_type={"حذف": 2}), S(by_type={"حذف": 1, "اضافه": 1})])
    assert d["counts"] == {"حذف": 3, "اضافه": 1} and d["shares"]["حذف"] == 0.75


def test_clean_student_code():
    assert clean_student_code("  S-014 ") == "s-014"
    assert clean_student_code("علي") == "علی"
    assert clean_student_code("") is None and clean_student_code(None) is None
    for bad in ["a/b", "x" * 41, "a;drop", "<script>"]:
        try:
            clean_student_code(bad)
            assert False, bad
        except ValueError:
            pass


def test_storage_roundtrip_and_delete():
    with tempfile.TemporaryDirectory() as d:
        st = Storage(Path(d) / "sub" / "t.db")
        rec = build_session_record(
            {"words": 10, "sentences": 1, "seconds": 30, "wpm": 20.0},
            {"active_wpm": 25.0, "paste_events": 0,
             "corrections": {"correction_rate": 0.1}, "pauses": {"count": 2, "longest_seconds": 4.0}},
            {"total_errors": 2, "error_rate": 0.2, "by_type": {"حذف": 2}},
            [{"written": "کتب", "correct": "کتاب", "type": "حذف", "confusion": None}])
        a = st.save_session("s-1", rec)
        b = st.save_session("s-1", rec)
        st.save_session("s-2", rec)
        assert (a["number"], b["number"]) == (1, 2)
        sess = st.list_sessions("s-1")
        assert len(sess) == 2 and sess[0]["errors"][0]["written"] == "کتب"
        assert sess[0]["by_type"] == {"حذف": 2} and sess[0]["paste"] is False
        assert st.list_sessions("nobody") == []
        assert st.delete_student("s-1") == 2
        assert st.list_sessions("s-1") == [] and len(st.list_sessions("s-2")) == 1
        assert st.delete_student("s-1") == 0


def test_summarize_student_shape():
    s = summarize_student([S(error_rate=0.2, wpm=5), S(error_rate=0.1, wpm=6)])
    assert s["session_count"] == 2 and "caveat" in s and "progress" in s
    assert "errors" not in s["sessions"][0]


def test_aggregate_keys_and_storage_keys_and_migration():
    import sqlite3
    from core.analytics import aggregate_keys
    sess = [{"keys": {"KeyA": {"n": 3, "fixed": 1, "gap_sum": 300.0, "gap_n": 3}}},
            {"keys": {"KeyA": {"n": 2, "fixed": 0, "gap_sum": 100.0, "gap_n": 2}, "KeyB": {"n": 1, "fixed": 1, "gap_sum": 0, "gap_n": 0}}},
            {}]
    t = aggregate_keys(sess)
    assert t["KeyA"] == {"n": 5, "fixed": 1, "gap_sum": 400.0, "gap_n": 5} and t["KeyB"]["fixed"] == 1
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "old.db"
        # دیتابیس قدیمی بدون ستون keys
        con = sqlite3.connect(db)
        con.executescript("""CREATE TABLE students (id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL, words INTEGER, sentences INTEGER, seconds REAL, wpm REAL, active_wpm REAL, total_errors INTEGER,
        error_rate REAL, correction_rate REAL, pause_count INTEGER, longest_pause REAL, paste INTEGER NOT NULL DEFAULT 0,
        by_type TEXT NOT NULL DEFAULT '{}', errors TEXT NOT NULL DEFAULT '[]');
        INSERT INTO students(code, created_at) VALUES ('old', 'x');
        INSERT INTO sessions(student_id, created_at) VALUES (1, 'x');""")
        con.commit(); con.close()
        st = Storage(db)
        assert st.list_sessions("old")[0]["keys"] == {}
        st.save_session("old", {"keys": sess[0]["keys"]})
        all_s = st.list_sessions("old")
        assert len(all_s) == 2 and sorted(x["keys"].get("KeyA", {}).get("n", 0) for x in all_s) == [0, 3]
