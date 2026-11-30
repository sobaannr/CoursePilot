import os
import pytest
os.environ["COURSEPILOT_OFFLINE"] = "1"
from fastapi.testclient import TestClient
from coursepilot.catalogue import ROOT
from coursepilot.recsys import DEFAULT_WEIGHTS, CourseHub
from coursepilot.transcript import parse_transcript, resolve_rows
from coursepilot.webapp import app

SAMPLE = (ROOT / "data" / "sample_transcript.csv").read_bytes()


@pytest.fixture(scope="module")
def hub():
    return CourseHub()


@pytest.fixture(scope="module")
def rows():
    return parse_transcript(SAMPLE, "sample_transcript.csv")["rows"]


def test_parse_csv_and_text(hub, rows):
    assert len(rows) == 26
    resolved = resolve_rows(rows, hub.by_code)
    assert all(r["course_id"] is not None for r in resolved)  # every row is a FAST course
    text = "Fall 2024\nCS2001 Data Structures 3 B+\nLinear Algebra 3 C\nMT2005 Probability 3 85\nrandom header line"
    parsed = parse_transcript(text)["rows"]
    assert [r["grade"] for r in parsed] == ["B+", "C", "A-"]  # 85% -> A- on the 82-85 band
    assert parsed[0]["semester"] == "Fall 2024"
    mapped = resolve_rows(parsed, hub.by_code)
    assert mapped[1]["course_id"] == "MT1004"


FAST_TWO_COLUMN = """INTERIM TRANSCRIPT
Fall 2023 Spring 2024
Code Course Title Crd Pnt Grd Rmk Code Course Title Crd Pnt Grd Rmk
CL 1002 Programming Fundamentals - Lab 1 2.00 C CL 1004 Object Oriented Programming - Lab 1 2.67 B-
CS 1002 Programming Fundamentals 3 3.00 B CS 1004 Object Oriented Programming 3 2.33 C+
MT 1003 Calculus and Analytical Geometry 3 3.33 B+ EE 1005 Digital Logic Design 3 3.67 A-
SS 1007 Islamic Studies/Ethics 2 4.00 A+ SS 1018 Understanding Holy Quran 1 S NC
Credits Attempted: 16 GPA: 3.35 Credits Attempted: 32 GPA: 3.33
Fall 2026
CS 4053 Recommender Systems 3 I
CS 4091 Final Year Project - I 3 I
XY 9999 Underwater Basket Weaving 3 3.00 B
"""


def test_fast_two_column_transcript(hub):
    parsed = parse_transcript(FAST_TWO_COLUMN)["rows"]
    by = {r["code"]: r for r in parsed}
    assert {"CL1002", "CL1004", "CS1002", "CS1004", "MT1003", "EE1005", "SS1007", "SS1018", "CS4053", "CS4091"} <= by.keys()
    assert by["CS1004"]["grade"] == "C+" and by["CS1004"]["semester"] == "Spring 2024"
    assert by["MT1003"]["semester"] == "Fall 2023"
    assert by["SS1018"]["grade"] == "S" and by["CS4091"]["grade"] == "I"
    assert by["CS4091"]["title"].startswith("Final Year Project")
    res = hub.recommend(parsed, {})
    prof = res["profile"]
    assert "CS4053" in prof["in_progress"] and not res["courses"]["CS4053"]["eligible"]
    assert prof["not_fast"] == 1
    graded = [r for r in prof["rows"]]
    assert {r["code"] for r in graded} >= {"CS1002", "MT1003", "SS1007"}
    assert all(r["points"] is not None for r in graded)


def test_points_used_when_grade_unreadable():
    row = parse_transcript("CS 2001 Data Structures 3 3.67 ?")["rows"][0]
    assert row["grade"] == "A-" and row["points"] == 3.67


def test_ocr_style_misreads():
    rows = parse_transcript("SS1007IslamicStudies/Ethics 2 4.00 A+\n"
                            "CL1004 ObjectOriented Programming-Lab 1 2.67 B\n"   # sign dropped by OCR
                            "CS 2006 Operating Systems 3 3.C0 B\n"               # 0 read as C
                            "CS3002 InformationSecurity 3\n")["rows"]           # in progress: no points yet
    got = {r["code"]: (r["grade"], r["points"]) for r in rows}
    assert got == {"SS1007": ("A+", 4.0), "CL1004": ("B-", 2.67), "CS2006": ("B", 3.0), "CS3002": ("I", None)}


def test_scanned_pdf_without_ocr_explains(monkeypatch):
    import io as _io
    from PIL import Image
    from coursepilot import transcript as tr
    buf = _io.BytesIO()
    Image.new("RGB", (200, 200), "white").save(buf, "PDF")
    monkeypatch.setattr(tr, "ocr_available", lambda: False)
    with pytest.raises(tr.ScannedDocumentError, match="scanned image"):
        tr.parse_transcript(buf.getvalue(), "scan.pdf")
    r = client.post("/api/transcript/parse", files={"file": ("scan.pdf", buf.getvalue(), "application/pdf")})
    assert r.status_code == 422 and "scanned" in r.json()["detail"]


def test_ocr_boxes_rebuild_skewed_two_column_rows():
    from coursepilot.transcript import _parse_lines, rows_from_boxes
    def box(x, y, w, text, slope=0.03):
        return ([[x, y], [x + w, y + slope * w], [x + w, y + 18 + slope * w], [x, y + 18]], text, 0.9)
    boxes = []
    for i, (lcode, ltitle, lp, lg, rcode, rtitle, rp, rg) in enumerate([
            ("CS 1002", "Programming Fundamentals", "3.00", "B", "CS 1004", "Object Oriented Programming", "2.33", "C+"),
            ("MT 1003", "Calculus and Analytical Geometry", "3.33", "B+", "EE 1005", "Digital Logic Design", "3.67", "A-")]):
        y = 300 + i * 30
        boxes += [box(90, y + 0.03 * 90, 60, lcode), box(160, y + 0.03 * 160, 250, ltitle), box(420, y + 0.03 * 420, 12, "3"),
                  box(450, y + 0.03 * 450, 40, lp), box(500, y + 0.03 * 500, 25, lg),
                  box(600, y + 0.03 * 600, 60, rcode), box(670, y + 0.03 * 670, 250, rtitle), box(930, y + 0.03 * 930, 12, "3"),
                  box(960, y + 0.03 * 960, 40, rp), box(1010, y + 0.03 * 1010, 25, rg)]
    boxes.append(box(250, 260 + 0.03 * 250, 90, "Fall 2023"))
    boxes.append(box(760, 260 + 0.03 * 760, 100, "Spring 2024"))
    rows, _ = _parse_lines(rows_from_boxes(boxes))
    got = {r["code"]: (r["grade"], r["semester"]) for r in rows}
    assert got == {"CS1002": ("B", "Fall 2023"), "CS1004": ("C+", "Spring 2024"),
                   "MT1003": ("B+", "Fall 2023"), "EE1005": ("A-", "Spring 2024")}


def test_all_engines_active_with_full_profile(hub, rows):
    prof = {"query": "deploy machine learning models", "interests": {"machine learning": 4},
            "goal": "research", "program": "BS AI", "year": 4}
    res = hub.recommend(rows, prof, {"CS4053": 9}, ["CS4112"])
    assert set(res["active"]) == set(DEFAULT_WEIGHTS)
    assert all(res["active"].values())
    for key in DEFAULT_WEIGHTS:
        assert res["lists"][key], key
    hyb = [res["courses"][c]["hybrid"] for c in res["lists"]["hybrid"]]
    assert hyb == sorted(hyb, reverse=True)
    # Completed courses are never recommended.
    completed = set(res["profile"]["completed"])
    assert not completed & set(res["lists"]["hybrid"])


def test_cold_start_still_recommends(hub):
    res = hub.recommend()
    assert res["lists"]["hybrid"] and res["lists"]["top_rated"]
    assert not res["active"]["content"] and not res["active"]["session"]
    assert not res["improvement"]["has_transcript"]


def test_grade_prediction_and_improvement(hub, rows):
    res = hub.recommend(rows, {})
    grades = [res["courses"][c]["grade"]["points"] for c in res["lists"]["score_highest"]]
    assert grades == sorted(grades, reverse=True)
    assert all(0 <= g <= 4 for g in grades)
    imp = res["improvement"]
    # The sample student has C-range maths grades.
    assert imp["weak_skills"] and imp["weak_skills"][0]["key"] == "mathematics"
    assert imp["projection"]["after"] > 0


def test_failed_prerequisite_blocks_course(hub):
    rows = [{"code": c, "title": "", "credits": 3, "grade": "A"} for c in ("CS1002", "CS1004")]
    rows.append({"code": "CS2001", "title": "", "credits": 3, "grade": "F"})
    res = hub.recommend(rows, {})
    assert not res["courses"]["CS4045"]["eligible"]
    assert any(f["code"] == "CS2001" for f in res["improvement"]["failed"])


def test_evaluation_beats_baselines(hub):
    ev = hub.evaluation
    grade = {r["method"]: r["rmse"] for r in ev["grade_prediction"]}
    assert grade["Hybrid grade blend"] < grade["Course mean (baseline)"]
    rank = {r["key"]: r["ndcg"] for r in ev["ranking"]}
    assert rank["hybrid"] > rank["random"] and rank["hybrid"] > rank["popularity"]


client = TestClient(app)


def test_web_api():
    assert client.get("/").status_code == 200
    cat = client.get("/api/catalogue").json()
    assert len(cat["courses"]) == 74 and len(cat["engines"]) == 10
    up = client.post("/api/transcript/parse", files={"file": ("t.csv", SAMPLE, "text/csv")}).json()
    assert len(up["rows"]) == 26
    body = {"transcript": up["rows"], "profile": {"interests": {"databases": 5}}, "ratings": {"CS4064": 10}}
    rec = client.post("/api/recommend", json=body).json()
    assert rec["profile"]["has_transcript"] and rec["lists"]["hybrid"]
    det = client.post("/api/course/CS4087", json=body).json()
    assert det["more_like_this"] and det["skill_breakdown"]
    assert client.post("/api/course/NOPE", json={}).status_code == 404
    assert client.post("/api/recommend", json={"profile": {"goal": "astronaut"}}).status_code == 422
    assert client.post("/api/transcript/parse", files={"file": ("x.pdf", b"%PDF-broken", "application/pdf")}).status_code == 422
