"""FAST-NUCES transcript ingestion: PDF (typed or scanned), photo, CSV or pasted text
-> normalised, skill-mapped course rows.

FAST transcripts print two semesters side by side, codes as "CS 1002", columns
Code | Course Title | Crd | Pnt | Grd | Rmk, and status grades S (satisfactory,
non-credit), I (in progress) and W (withdrawn). Only FAST-NUCES courses are accepted.
Nothing is stored; the UI lets the student correct every row.
"""
import csv
import io
import json
import re
from functools import lru_cache
from .catalogue import ROOT
from .skills import (FOUNDATION_COURSES, GRADE_POINTS, LAB_SKILLS, NON_ACADEMIC_KEYWORDS, TITLE_TAGS,
                     canonical, letter, marks_to_points, normalise, skills_for_tags)

# Two capital letters + four digits; OCR often reads 0 as O and 1 as I/l, and may glue
# the title straight onto the code ("SS1007IslamicStudies").
CODE_RE = re.compile(r"\b([A-Z]{2})\s?-?\s?([0-9OIl]{4})(?![0-9])")
GRADE_RE = re.compile(r"(?<![A-Za-z0-9])(A\+|A-|B\+|B-|C\+|C-|D\+|A|B|C|D|F)(?![A-Za-z0-9+])")
STATUS_RE = re.compile(r"(?<![A-Za-z0-9])(I|S|W|WF|NC)(?![A-Za-z0-9])")
NUM_RE = re.compile(r"(?<![A-Za-z0-9.])(\d{1,3}(?:\.\d+)?)(?![A-Za-z0-9])")
TERM_RE = re.compile(r"\b(Fall|Spring|Summer)\s*[-']?\s*(\d{4})\b", re.I)
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 200
STATUS_GRADES = {"I": "in_progress", "S": "passed", "W": "withdrawn", "WF": "withdrawn"}

HEADER_ALIASES = {
    "code": {"code", "course code", "course_code", "coursecode", "course no", "course id", "subject code"},
    "title": {"title", "course", "course title", "course name", "name", "subject", "course_title"},
    "credits": {"credits", "credit", "credit hours", "ch", "cr", "crd", "cr hrs", "credit_hours", "crhrs", "hours"},
    "grade": {"grade", "grd", "letter", "letter grade", "grade letter", "final grade"},
    "marks": {"marks", "score", "percentage", "percent", "total"},
    "points": {"points", "pnt", "grade points", "gp", "gpa", "quality points"},
    "semester": {"semester", "term", "session"},
}


class ScannedDocumentError(ValueError):
    """Raised when a document is an image and no OCR engine is installed."""


# ----------------------------------------------------------------- FAST course list
@lru_cache(maxsize=1)
def fast_courses():
    path = ROOT / "data" / "fast_courses.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {c["code"]: c["title"] for c in data["courses"]}


def norm_code(prefix, digits):
    return prefix + digits.replace("O", "0").replace("I", "1").replace("l", "1")


def infer_tags(title):
    t = f" {canonical(title)} "
    tags = []
    for key, tag in TITLE_TAGS:
        if key in t and tag not in tags:
            tags.append(tag)
    return tags[:3]


# ----------------------------------------------------------------- OCR (optional)
def ocr_available():
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


@lru_cache(maxsize=1)
def _ocr_engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


def rows_from_boxes(boxes):
    """Rebuild table lines from OCR boxes [(points4, text, score)].

    Handles page skew and FAST's two-column layout: every box that starts with a course
    code anchors a row; boxes to its right (within its column, at the same deskewed
    height) are joined into that row's line.
    """
    items = []
    for pts, text, *_ in boxes:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0, x1 = min(xs), max(xs)
        items.append({"text": str(text).strip(), "x0": x0, "x1": x1, "xc": (x0 + x1) / 2,
                      "yc": sum(ys) / len(ys)})
    anchors = [it for it in items if CODE_RE.match(it["text"])]
    if not anchors:
        return []
    # Table columns = clusters of course-code x positions (FAST prints two per row).
    columns = []
    for x in sorted(a["x0"] for a in anchors):
        if not columns or x - columns[-1][-1] > 150:
            columns.append([x])
        else:
            columns[-1].append(x)
    col_starts = [min(c) for c in columns]

    def col_of(x):
        return max([i for i, s in enumerate(col_starts) if s <= x + 40] or [0])

    for it in items:
        it["col"] = col_of(it["x0"])
        it["members"] = []
    terms = []
    for it in items:
        m = TERM_RE.fullmatch(it["text"].replace(" ", ""))
        if m:
            it["term"] = f"{m.group(1).title()} {m.group(2)}"
            it["col"] = col_of(it["xc"])
            terms.append(it)
    for col in range(len(col_starts)):
        rows = sorted([a for a in anchors if a["col"] == col], key=lambda a: a["yc"])
        gaps = sorted(b["yc"] - a["yc"] for a, b in zip(rows, rows[1:]) if 8 < b["yc"] - a["yc"] < 80)
        pitch = gaps[len(gaps) // 2] if gaps else 22.0
        cells = [it for it in items if it["col"] == col and it not in anchors and "term" not in it]

        def nearest(it, slope):
            cands = [a for a in rows if it["x0"] >= a["x1"] - 8]
            if not cands:
                return None, 1e9
            best = min(cands, key=lambda a: abs(it["yc"] - a["yc"] - slope * (it["xc"] - a["xc"])))
            return best, abs(it["yc"] - best["yc"] - slope * (it["xc"] - best["xc"]))

        # Page tilt: the slope that lines cells up with their rows best.
        slope = min((s / 1000 for s in range(-80, 81, 2)),
                    key=lambda s: sum(min(nearest(it, s)[1], pitch / 2) for it in cells))
        for it in cells:
            a, d = nearest(it, slope)
            if a is not None and d <= 0.6 * pitch:
                a["members"].append(it)
    lines = []
    for a in sorted(anchors, key=lambda a: (a["col"], a["yc"])):
        line = " ".join(m["text"] for m in [a] + sorted(a["members"], key=lambda m: m["x0"]))
        above = [t for t in terms if t["col"] == a["col"] and t["yc"] < a["yc"]]
        term = max(above, key=lambda t: t["yc"])["term"] if above else None
        lines.append((line, term))
    return lines


def _ocr_images(images):
    import numpy as np
    engine = _ocr_engine()
    lines = []
    for img in images:
        result, _ = engine(np.asarray(img.convert("RGB")))
        lines.extend(rows_from_boxes(result or []))
    return lines


def _pdf_images(data):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(data)
    return [pdf[i].render(scale=2.2).to_pil() for i in range(min(len(pdf), 6))]


def _scanned_error(kind):
    return ScannedDocumentError(
        f"This {kind} is a scanned image, so it has no text to read. Install the free offline OCR engine "
        "(run: .venv\\Scripts\\python.exe -m pip install rapidocr_onnxruntime) and restart CoursePilot, "
        "or download the text PDF from the FAST portal, or enter your courses manually.")


# ----------------------------------------------------------------- parsing
def _header_map(header):
    mapping = {}
    for idx, cell in enumerate(header):
        key = canonical(cell or "")
        for field, aliases in HEADER_ALIASES.items():
            if key in aliases and field not in mapping:
                mapping[field] = idx
    return mapping


def _to_float(text):
    try:
        return float(str(text).strip().replace("%", ""))
    except (TypeError, ValueError):
        return None


def _grade_from(grade_text, marks_text=None, points_text=None):
    g = (grade_text or "").strip().upper().replace(" ", "")
    if g in GRADE_POINTS:
        return g, GRADE_POINTS[g]
    if g in STATUS_GRADES:
        return g, None
    for raw in (marks_text, grade_text):
        value = _to_float(raw)
        if value is not None and 4.0 < value <= 100:
            gp = marks_to_points(value)
            return letter(gp), gp
    value = _to_float(points_text) if points_text is not None else _to_float(grade_text)
    if value is not None and 0 <= value <= 4.0:
        return letter(value), value
    return None, None


def _parse_csv(text):
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if not rows:
        return None
    mapping = _header_map(rows[0])
    if not ({"grade", "marks", "points"} & mapping.keys()) or not ({"code", "title"} & mapping.keys()):
        return None
    out = []
    for r in rows[1:]:
        cell = lambda f: r[mapping[f]].strip() if f in mapping and mapping[f] < len(r) else ""
        grade, points = _grade_from(cell("grade"), cell("marks") or None, cell("points") or None)
        if grade is None:
            continue
        out.append({"code": cell("code").upper().replace(" ", "").replace("-", ""), "title": cell("title"),
                    "credits": _to_float(cell("credits")), "grade": grade, "points": points,
                    "semester": cell("semester") or None})
    return out


def _parse_segment(seg, term):
    """Parse 'CS 1002 Programming Fundamentals 3 3.33 B+' (code optional)."""
    cm = CODE_RE.match(seg)
    code = norm_code(cm.group(1), cm.group(2)) if cm else ""
    rest = seg[cm.end():] if cm else seg
    nums = [(m.start(), m.group(1)) for m in NUM_RE.finditer(rest)]
    grades = list(GRADE_RE.finditer(rest))
    first_num = nums[0][0] if nums else len(rest)
    title_end = min([first_num] + [g.start() for g in grades if g.start() > 3] + [len(rest)])
    title = rest[:title_end].strip(" -:,|")
    credits = next((float(v) for _, v in nums if float(v) in (1, 2, 3, 4) and "." not in v), None)
    points = next((float(v) for _, v in nums if "." in v and 0 <= float(v) <= 4), None)
    after_title = rest[title_end:]
    grade = None
    g_after = [g for g in GRADE_RE.finditer(after_title)]
    if g_after:
        grade = g_after[-1].group(1)
        if points is None:
            points = GRADE_POINTS[grade]
        elif abs(GRADE_POINTS[grade] - points) > 0.01:
            grade = letter(points)  # printed grade points are more reliable than a +/- sign
    else:
        st = [s.group(1) for s in STATUS_RE.finditer(rest[first_num:])] if nums else []
        st = [s for s in st if s != "NC"]
        if st:
            grade, points = st[-1], None
        elif points is not None:
            grade = letter(points)
        else:
            marks = next((float(v) for _, v in nums if 4 < float(v) <= 100), None)
            if marks is not None:
                points = marks_to_points(marks)
                grade = letter(points)
            elif code and credits is not None:
                grade = "I"  # FAST prints current courses with credits but no points yet
            else:
                return None
    if not code and not title:
        return None
    return {"code": code, "title": title, "credits": credits, "grade": grade, "points": points, "semester": term}


def _parse_lines(lines):
    out, unmatched = [], []
    terms = []
    for raw, forced_term in lines:
        line = " ".join(str(raw).replace("|", " ").replace("\t", " ").split())
        # OCR digit fixes inside grade points: "3.C0" / "4.O0" -> "3.00" / "4.00".
        line = re.sub(r"\b([0-4])[.,]([0-9OoC]{2})\b",
                      lambda m: m.group(1) + "." + m.group(2).translate(str.maketrans("OoC", "000")), line)
        if not line:
            continue
        found_terms = [f"{m.group(1).title()} {m.group(2)}" for m in TERM_RE.finditer(line)]
        codes = list(CODE_RE.finditer(line))
        if found_terms and not codes:
            terms = found_terms
            continue
        if codes:
            segs = [line[m.start():(codes[i + 1].start() if i + 1 < len(codes) else len(line))] for i, m in enumerate(codes)]
        else:
            segs = [line] if GRADE_RE.search(line) else []
        parsed_any = False
        for i, seg in enumerate(segs):
            term = forced_term or (terms[min(i, len(terms) - 1)] if terms else None)
            row = _parse_segment(seg, term)
            if row:
                out.append(row)
                parsed_any = True
        if not parsed_any and len(line) > 6 and any(ch.isdigit() for ch in line):
            unmatched.append(line)
    return out, unmatched


def parse_transcript(data, filename=""):
    """Parse uploaded bytes or text into raw rows. Returns {rows, unmatched, warnings, ocr}."""
    warnings, used_ocr = [], False
    lines = None
    name = filename.lower()
    if isinstance(data, bytes):
        if len(data) > MAX_BYTES:
            raise ValueError("File is larger than 8 MB.")
        if name.endswith(IMAGE_EXT) or data[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1", b"\xff\xd8\xff\xdb"):
            if not ocr_available():
                raise _scanned_error("photo")
            from PIL import Image
            lines = _ocr_images([Image.open(io.BytesIO(data))])
            used_ocr = True
        elif data[:5] == b"%PDF-" or name.endswith(".pdf"):
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise ValueError("The PDF is password protected. Export an unprotected copy or paste the text.")
            text = "\n".join((p.extract_text() or "") for p in reader.pages[:20])
            if len(CODE_RE.findall(text)) < 3:
                if not ocr_available():
                    raise _scanned_error("PDF")
                lines = _ocr_images(_pdf_images(data))
                used_ocr = True
            else:
                data = text
        else:
            data = data.decode("utf-8-sig", errors="replace")
    rows = None
    unmatched = []
    if lines is None:
        text = data
        first = text.splitlines()[0] if text.strip() else ""
        if name.endswith((".csv", ".tsv")) or ("," in first and not CODE_RE.search(first)):
            rows = _parse_csv(text)
        if rows is None:
            rows, unmatched = _parse_lines([(l, None) for l in text.splitlines()])
    else:
        rows, unmatched = _parse_lines(lines)
    if used_ocr:
        warnings.append("Read with OCR from a scanned image — please check every grade before analysing.")
    if not rows:
        warnings.append("No FAST-NUCES courses were recognised. Check the file or add rows manually.")
    if len(rows) > MAX_ROWS:
        rows = rows[:MAX_ROWS]
        warnings.append(f"Only the first {MAX_ROWS} rows were read.")
    return {"rows": rows, "unmatched": unmatched[:30], "warnings": warnings, "ocr": used_ocr}


# ----------------------------------------------------------------- matching
def match_course(code, title, by_code):
    """Map a transcript row to a FAST course. Returns (course_id, kind, title, skills, tags).

    kind: catalogue | foundation | fast | general | not_fast
    """
    code = (code or "").upper().replace(" ", "").replace("-", "")
    m = re.fullmatch(r"([A-Z]{2})([0-9OIl]{4})", code)
    if m:
        code = norm_code(m.group(1), m.group(2))
    fast = fast_courses()
    foundation = {f["code"]: f for f in FOUNDATION_COURSES}
    ctitle = canonical(title or "")
    if not code and ctitle:  # resolve a title-only row to its FAST code
        base = re.sub(r"\b(lab|laboratory)\b", "", ctitle).strip()
        is_lab = base != ctitle
        for fc, ft in fast.items():
            fbase = re.sub(r"\b(lab|laboratory)\b", "", canonical(ft)).strip()
            if fbase == base and (canonical(ft) != fbase) == is_lab:
                code = fc
                break
        if not code:
            for f in FOUNDATION_COURSES:
                if any(k in ctitle for k in f["keywords"]):
                    code = f["code"]
                    break
    if code in by_code:
        c = by_code[code]
        return code, "catalogue", c["title"], skills_for_tags(c["tags"]), c["tags"]
    if code in foundation:
        f = foundation[code]
        return code, "foundation", fast.get(code, f["title"]), normalise(f["skills"]), []
    if code in LAB_SKILLS:
        f = foundation[LAB_SKILLS[code]]
        return code, "foundation", fast.get(code, f["title"] + " - Lab"), normalise(f["skills"]), []
    if code in fast:
        ftitle = fast[code]
        low = canonical(ftitle)
        if any(k in low for k in NON_ACADEMIC_KEYWORDS):
            return code, "general", ftitle, {}, []
        tags = infer_tags(ftitle)
        if tags:
            return code, "fast", ftitle, skills_for_tags(tags), tags
        return code, "general", ftitle, {}, []
    return None, "not_fast", title or code, {}, []


def resolve_rows(rows, by_code):
    """Attach FAST course ids, skills, status and credit defaults; deduplicate repeats.

    Every returned row has status graded | passed | in_progress | withdrawn | not_fast.
    Only graded rows carry grade points.
    """
    resolved, seen = [], {}
    for raw in rows[:MAX_ROWS]:
        grade = (raw.get("grade") or "").upper().strip()
        points = raw.get("points")
        if grade in GRADE_POINTS:
            points = GRADE_POINTS[grade] if points is None else points
            status = "graded"
        elif grade in STATUS_GRADES:
            points, status = None, STATUS_GRADES[grade]
        elif points is not None:
            grade, status = letter(float(points)), "graded"
        else:
            continue
        cid, kind, title, skills, tags = match_course(raw.get("code"), raw.get("title"), by_code)
        if kind == "not_fast":
            status = "not_fast"
        credits = raw.get("credits")
        code = (raw.get("code") or "").upper().replace(" ", "").replace("-", "") or (cid or "")
        if not credits:
            credits = 1.0 if (cid or code).startswith(("CL", "EL", "SL", "AL")) else 3.0
        row = {"code": cid or code or "—", "course_id": cid, "title": title or raw.get("title") or code,
               "credits": float(credits), "grade": grade or None,
               "points": float(points) if points is not None else None,
               "kind": kind, "status": status, "skills": skills, "tags": tags,
               "semester": raw.get("semester"), "repeated": False}
        key = cid or canonical(row["title"])
        if key in seen and status != "not_fast":
            prev = resolved[seen[key]]
            if status == "graded" or prev["status"] != "graded":
                prev["superseded"] = True
                row["repeated"] = True
            else:
                continue
        seen[key] = len(resolved)
        resolved.append(row)
    return [r for r in resolved if not r.get("superseded")]
