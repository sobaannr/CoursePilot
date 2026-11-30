"""Build data/fast_courses.json: every FAST-NUCES course code the transcript parser accepts.

Sources
  * data/sources/catalogue_extracted.txt — the table of contents of the official 2026
    FAST computing catalogue (CS, SE, AI, CY, DS courses with titles).
  * GENERAL — FAST general-education, maths, science and lab courses as they appear on
    FAST transcripts (the computing catalogue does not index them).

Run: .venv\\Scripts\\python.exe scripts\\build_fast_courses.py
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "sources" / "catalogue_extracted.txt"
OUT = ROOT / "data" / "fast_courses.json"

# Codes and titles exactly as printed on FAST transcripts.
GENERAL = {
    "CL1000": "Introduction to Information and Communication Technology",
    "CL1002": "Programming Fundamentals - Lab", "CL1004": "Object Oriented Programming - Lab",
    "CL2001": "Data Structures - Lab", "CL2005": "Database Systems - Lab", "CL2006": "Operating Systems - Lab",
    "CL3001": "Computer Networks - Lab", "AL2002": "Artificial Intelligence - Lab",
    "EE1005": "Digital Logic Design", "EL1005": "Digital Logic Design - Lab",
    "EE2003": "Computer Organization and Assembly Language", "EL2003": "Computer Organization and Assembly Language - Lab",
    "EE3009": "Computer Architecture",
    "MT1003": "Calculus and Analytical Geometry", "MT1004": "Linear Algebra", "MT1008": "Multivariable Calculus",
    "MT2005": "Probability and Statistics", "MT3001": "Graph Theory",
    "NS1001": "Applied Physics",
    "SL1012": "Functional English - Lab", "SL1014": "Expository Writing - Lab",
    "SS1007": "Islamic Studies/Ethics", "SS1012": "Functional English", "SS1013": "Ideology and Constitution of Pakistan",
    "SS1014": "Expository Writing", "SS1018": "Understanding Holy Quran", "SS1019": "Understanding Sirat-Un-Nabi (PBUH)",
    "SS2012": "Technical and Business Writing", "SS2018": "Sociology", "SS2043": "Civics and Community Engagement",
    "AF1001": "Fundamentals of Accounting",
}

TOC = re.compile(r"^\s*([A-Z]{2})\s?(\d{4})\s+(.+?)\s+(\d{1,3})\s*$")


def main():
    courses = {}
    for line in SRC.read_text(encoding="utf-8", errors="replace").splitlines()[:3000]:
        m = TOC.match(line)
        if m:
            code = m.group(1) + m.group(2)
            title = re.sub(r"\s+", " ", m.group(3)).replace("–", "-").strip()
            courses.setdefault(code, {"code": code, "title": title, "source": "catalogue_toc"})
    for code, title in GENERAL.items():
        courses.setdefault(code, {"code": code, "title": title, "source": "fast_transcript"})
    payload = {"name": "FAST-NUCES course codes", "count": len(courses),
               "courses": sorted(courses.values(), key=lambda c: c["code"])}
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(courses)} FAST courses to {OUT}")


if __name__ == "__main__":
    main()
