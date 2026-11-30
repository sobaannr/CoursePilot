"""Skill dimensions shared by the transcript parser, the simulated cohort and the engines.

Every course (catalogue course or common foundation course) is mapped to a weight
vector over ten skill areas. Transcript grades are projected onto these areas to
build a student's aptitude profile, which in turn drives grade prediction and
improvement advice.
"""
import re

SKILLS = [
    ("programming", "Programming"),
    ("mathematics", "Mathematics & Statistics"),
    ("algorithms", "Algorithms & Theory"),
    ("systems", "Systems & Architecture"),
    ("data", "Data & Databases"),
    ("ai", "AI & Machine Learning"),
    ("security", "Networks & Security"),
    ("software", "Software Engineering"),
    ("design", "Design & Communication"),
    ("business", "Business & Management"),
]
SKILL_KEYS = [k for k, _ in SKILLS]
SKILL_LABELS = dict(SKILLS)

# Topic tag -> skill-area weights (unnormalised).
TAG_SKILLS = {
    "algorithms": {"algorithms": 1, "mathematics": .4, "programming": .3},
    "artificial intelligence": {"ai": 1, "mathematics": .5, "algorithms": .4, "programming": .3},
    "bioinformatics": {"data": .6, "mathematics": .5, "ai": .4, "programming": .3},
    "blockchain": {"security": .8, "algorithms": .5, "programming": .4, "systems": .3},
    "business analytics": {"business": 1, "data": .6, "mathematics": .4},
    "cloud computing": {"systems": 1, "security": .5, "software": .3},
    "computer graphics": {"mathematics": 1, "programming": .6, "algorithms": .4},
    "computer vision": {"ai": 1, "mathematics": .7, "programming": .4},
    "cybersecurity": {"security": 1, "systems": .5, "programming": .3},
    "data engineering": {"data": 1, "systems": .5, "programming": .5},
    "data science": {"data": .8, "mathematics": .8, "ai": .6, "programming": .4},
    "databases": {"data": 1, "programming": .3},
    "deep learning": {"ai": 1, "mathematics": .8, "programming": .5},
    "design": {"design": 1, "software": .3},
    "devops": {"systems": .8, "software": .8, "programming": .4},
    "finance": {"business": .8, "mathematics": .7, "data": .5},
    "game development": {"programming": 1, "mathematics": .5, "design": .4},
    "geospatial": {"data": .7, "mathematics": .5},
    "human computer interaction": {"design": 1, "software": .4},
    "information retrieval": {"algorithms": .6, "ai": .6, "data": .5, "programming": .3},
    "internet of things": {"systems": .8, "security": .7, "programming": .4},
    "knowledge graphs": {"data": .7, "ai": .5, "algorithms": .4},
    "machine learning": {"ai": 1, "mathematics": .8, "programming": .4},
    "mathematics": {"mathematics": 1},
    "mlops": {"ai": .6, "systems": .6, "software": .6, "programming": .4},
    "mobile development": {"programming": 1, "software": .6, "design": .4},
    "natural language processing": {"ai": 1, "mathematics": .5, "programming": .4},
    "networks": {"security": 1, "systems": .6},
    "programming": {"programming": 1},
    "project management": {"business": .8, "software": .7, "design": .4},
    "recommender systems": {"ai": .8, "mathematics": .6, "data": .5, "algorithms": .4},
    "robotics": {"ai": .7, "mathematics": .8, "systems": .5, "programming": .5},
    "signal processing": {"mathematics": 1, "algorithms": .4, "programming": .3},
    "simulation": {"mathematics": .9, "programming": .5, "algorithms": .3},
    "software engineering": {"software": 1, "programming": .5},
    "systems": {"systems": 1, "programming": .3},
    "testing": {"software": 1, "programming": .5},
    "web development": {"programming": .8, "software": .6, "design": .4},
}

HANDS_ON_TAGS = {"programming", "web development", "mobile development", "game development", "devops",
                 "mlops", "cloud computing", "testing", "software engineering", "data engineering",
                 "internet of things", "robotics", "databases", "cybersecurity"}
THEORY_TAGS = {"mathematics", "algorithms", "signal processing", "simulation", "computer graphics",
               "machine learning", "deep learning", "recommender systems", "information retrieval",
               "knowledge graphs", "natural language processing", "computer vision"}

# FAST-NUCES general courses (maths, science, writing, hardware) with their real
# transcript codes. They are not in the elective catalogue but carry skill evidence.
FOUNDATION_COURSES = [
    {"code": "MT1003", "title": "Calculus and Analytical Geometry", "credits": 3,
     "keywords": ["calculus and analytical", "analytical geometry"], "skills": {"mathematics": 1}},
    {"code": "MT1004", "title": "Linear Algebra", "credits": 3,
     "keywords": ["linear algebra"], "skills": {"mathematics": 1, "ai": .2}},
    {"code": "MT1008", "title": "Multivariable Calculus", "credits": 3,
     "keywords": ["multivariable", "differential equations", "vector calculus"], "skills": {"mathematics": 1}},
    {"code": "MT2005", "title": "Probability and Statistics", "credits": 3,
     "keywords": ["probability", "statistics"], "skills": {"mathematics": .9, "data": .4, "ai": .2}},
    {"code": "MT3001", "title": "Graph Theory", "credits": 3,
     "keywords": ["graph theory"], "skills": {"mathematics": .8, "algorithms": .6}},
    {"code": "NS1001", "title": "Applied Physics", "credits": 3,
     "keywords": ["physics"], "skills": {"mathematics": .7, "systems": .2}},
    {"code": "EE1005", "title": "Digital Logic Design", "credits": 3,
     "keywords": ["digital logic"], "skills": {"systems": .8, "mathematics": .3}},
    {"code": "EE2003", "title": "Computer Organization and Assembly Language", "credits": 3,
     "keywords": ["assembly", "computer organization"], "skills": {"systems": 1, "programming": .4}},
    {"code": "EE3009", "title": "Computer Architecture", "credits": 3,
     "keywords": ["computer architecture"], "skills": {"systems": 1, "algorithms": .2}},
    {"code": "CL1000", "title": "Introduction to Information and Communication Technology", "credits": 1,
     "keywords": ["information and communication", "introduction to ict"], "skills": {"programming": .5, "systems": .3}},
    {"code": "SS1012", "title": "Functional English", "credits": 2,
     "keywords": ["functional english", "english"], "skills": {"design": 1}},
    {"code": "SS1014", "title": "Expository Writing", "credits": 2,
     "keywords": ["expository writing"], "skills": {"design": 1}},
    {"code": "SS2012", "title": "Technical and Business Writing", "credits": 3,
     "keywords": ["technical and business writing", "business writing"], "skills": {"design": .8, "business": .3}},
    {"code": "AF1001", "title": "Fundamentals of Accounting", "credits": 3,
     "keywords": ["accounting"], "skills": {"business": 1, "mathematics": .2}},
]
# Labs that accompany a theory course share its skills.
LAB_SKILLS = {"EL1005": "EE1005", "EL2003": "EE2003", "SL1012": "SS1012", "SL1014": "SS1014"}
# Title keyword -> topic tag, used for FAST courses outside the curated catalogue.
TITLE_TAGS = [
    ("machine learning", "machine learning"), ("reinforcement", "machine learning"), ("deep learning", "deep learning"),
    ("neural", "deep learning"), ("generative", "deep learning"), ("artificial intelligence", "artificial intelligence"),
    ("intelligent", "artificial intelligence"), ("agent", "artificial intelligence"), ("language processing", "natural language processing"),
    ("vision", "computer vision"), ("image", "computer vision"), ("recommender", "recommender systems"),
    ("data science", "data science"), ("analytics", "data science"), ("data mining", "data science"),
    ("database", "databases"), ("dbms", "databases"), ("data warehous", "data engineering"), ("big data", "data engineering"),
    ("data engineering", "data engineering"), ("security", "cybersecurity"), ("cyber", "cybersecurity"),
    ("forensic", "cybersecurity"), ("cryptograph", "cybersecurity"), ("hacking", "cybersecurity"), ("malware", "cybersecurity"),
    ("network", "networks"), ("cloud", "cloud computing"), ("distributed", "systems"), ("parallel", "systems"),
    ("operating system", "systems"), ("architecture", "systems"), ("embedded", "internet of things"),
    ("internet of things", "internet of things"), ("software", "software engineering"), ("requirement", "software engineering"),
    ("testing", "testing"), ("quality", "testing"), ("project management", "project management"), ("web", "web development"),
    ("mobile", "mobile development"), ("game", "game development"), ("graphics", "computer graphics"),
    ("human computer", "human computer interaction"), ("user experience", "human computer interaction"),
    ("usability", "human computer interaction"), ("algorithm", "algorithms"), ("automata", "algorithms"),
    ("compiler", "algorithms"), ("data structure", "algorithms"), ("theory of", "algorithms"), ("discrete", "mathematics"),
    ("calculus", "mathematics"), ("algebra", "mathematics"), ("statistic", "mathematics"), ("probability", "mathematics"),
    ("numerical", "mathematics"), ("quantum", "mathematics"), ("optimization", "mathematics"), ("programming", "programming"),
    ("object oriented", "programming"), ("devops", "devops"), ("mlops", "mlops"), ("blockchain", "blockchain"),
    ("robot", "robotics"), ("information retrieval", "information retrieval"), ("knowledge", "knowledge graphs"),
    ("business", "business analytics"), ("finance", "finance"), ("fintech", "finance"), ("entrepreneur", "project management"),
    ("bioinformatics", "bioinformatics"), ("geographic", "geospatial"), ("simulation", "simulation"), ("signal", "signal processing"),
    ("design and analysis", "algorithms"), ("design", "design"),
]
# FAST general-education courses: counted in CGPA, but carry no technical skill evidence.
NON_ACADEMIC_KEYWORDS = ["islamic", "pakistan", "quran", "sirat", "ideology", "civics", "sociology", "psychology",
                         "sports", "seerat", "community engagement", "final year project", "professional practice"]

GRADE_POINTS = {"A+": 4.0, "A": 4.0, "A-": 3.67, "B+": 3.33, "B": 3.0, "B-": 2.67, "C+": 2.33,
                "C": 2.0, "C-": 1.67, "D+": 1.33, "D": 1.0, "F": 0.0}
LETTERS = [("A", 3.84), ("A-", 3.5), ("B+", 3.17), ("B", 2.84), ("B-", 2.5), ("C+", 2.17),
           ("C", 1.84), ("C-", 1.5), ("D+", 1.17), ("D", 0.84)]


def letter(points):
    for name, cut in LETTERS:
        if points >= cut:
            return name
    return "F"


def marks_to_points(marks):
    """Convert a 0-100 percentage into grade points using a common FAST-like scale."""
    bands = [(86, 4.0), (82, 3.67), (78, 3.33), (74, 3.0), (70, 2.67), (66, 2.33), (62, 2.0),
             (58, 1.67), (54, 1.33), (50, 1.0)]
    for cut, gp in bands:
        if marks >= cut:
            return gp
    return 0.0


def normalise(weights):
    total = sum(weights.values())
    return {k: v / total for k, v in weights.items()} if total else {}


def skills_for_tags(tags):
    out = {}
    for tag in tags:
        for k, v in TAG_SKILLS.get(tag, {}).items():
            out[k] = out.get(k, 0) + v
    return normalise(out)


def style_of(tags):
    """Return the share of hands-on (vs theory) content in [0, 1]."""
    h = sum(t in HANDS_ON_TAGS for t in tags)
    t = sum(t in THEORY_TAGS for t in tags)
    return 0.5 if h + t == 0 else h / (h + t)


def canonical(text):
    return re.sub(r"[^a-z0-9 ]+", " ", text.lower()).strip()
