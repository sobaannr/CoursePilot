"""Deterministic simulated student cohort.

No real student records are available, so collaborative, demographic, context-aware
and popularity engines learn from a *synthetic* cohort generated from a transparent
latent-skill model. Every number derived from it is labelled "simulated" in the UI.
"""
from dataclasses import dataclass
import numpy as np
from .skills import FOUNDATION_COURSES, SKILL_KEYS, normalise, skills_for_tags, style_of

GRADE_GRID = np.array([0.0, 1.0, 1.33, 1.67, 2.0, 2.33, 2.67, 3.0, 3.33, 3.67, 4.0])
PROGRAMS = {"BS CS": .40, "BS AI": .20, "BS DS": .15, "BS SE": .15, "BS CY": .10}
PROGRAM_SKILL_BIAS = {
    "BS CS": {"programming": .15, "algorithms": .2},
    "BS AI": {"ai": .35, "mathematics": .2},
    "BS DS": {"data": .35, "mathematics": .2},
    "BS SE": {"software": .35, "design": .15},
    "BS CY": {"security": .4, "systems": .2},
}
PROGRAM_TAGS = {
    "BS CS": ["algorithms", "systems", "programming", "computer graphics", "game development"],
    "BS AI": ["machine learning", "deep learning", "computer vision", "natural language processing", "robotics"],
    "BS DS": ["data science", "data engineering", "databases", "business analytics", "machine learning"],
    "BS SE": ["software engineering", "testing", "project management", "web development", "devops"],
    "BS CY": ["cybersecurity", "networks", "blockchain", "cloud computing", "systems"],
}
GOALS = {"industry": .45, "research": .20, "startup": .15, "higher studies": .20}
GOAL_TAGS = {
    "industry": ["cloud computing", "devops", "web development", "data engineering", "databases",
                 "mobile development", "testing", "mlops", "cybersecurity"],
    "research": ["machine learning", "deep learning", "computer vision", "natural language processing",
                 "information retrieval", "recommender systems", "knowledge graphs", "robotics", "bioinformatics"],
    "startup": ["web development", "mobile development", "business analytics", "project management",
                "human computer interaction", "design", "blockchain", "finance"],
    "higher studies": ["mathematics", "algorithms", "machine learning", "signal processing", "simulation",
                       "data science", "deep learning"],
}


@dataclass
class Cohort:
    columns: list          # course ids with a grade column
    electives: list        # elective codes (rating columns)
    F: np.ndarray          # course x skill weights
    G: np.ndarray          # students x columns grade points (nan = not taken)
    R: np.ndarray          # students x electives ratings 1-10 (nan = not rated)
    students: list         # metadata dicts
    meta: dict             # per elective: workload, difficulty, style


def goal_affinity(goal, tags):
    gt = GOAL_TAGS.get(goal, [])
    return (sum(t in gt for t in tags) / max(len(tags), 1)) * 2 - 0.5


def _skill_vec(weights):
    return np.array([weights.get(k, 0.0) for k in SKILL_KEYS])


def build_cohort(courses, n=600, seed=7):
    rng = np.random.default_rng(seed)
    foundation = [(f["code"], normalise(f["skills"]), []) for f in FOUNDATION_COURSES]
    cores = [(c["code"], skills_for_tags(c["tags"]), c["tags"]) for c in courses if c["category"] == "core"]
    electives = [c for c in courses if c["category"] == "elective"]
    elec = [(c["code"], skills_for_tags(c["tags"]), c["tags"]) for c in electives]
    allc = foundation + cores + elec
    columns = [c[0] for c in allc]
    F = np.vstack([_skill_vec(c[1]) for c in allc])
    col_idx = {c: i for i, c in enumerate(columns)}
    tags_all = sorted({t for c in courses for t in c["tags"]})
    tag_idx = {t: i for i, t in enumerate(tags_all)}
    FT = np.vstack([_skill_vec(skills_for_tags([t])) for t in tags_all])

    math_w = F[:, SKILL_KEYS.index("mathematics")]
    difficulty = 0.25 * math_w + rng.normal(0, 0.15, len(columns))
    quality = rng.normal(0, 0.55, len(elec))

    progs = list(PROGRAMS)
    goals = list(GOALS)
    students, G, R = [], np.full((n, len(columns)), np.nan), np.full((n, len(elec)), np.nan)
    gen = rng.normal(size=n)
    for s in range(n):
        program = progs[rng.choice(len(progs), p=list(PROGRAMS.values()))]
        goal = goals[rng.choice(len(goals), p=list(GOALS.values()))]
        year = int(rng.choice([3, 4], p=[.4, .6]))
        z = 0.6 * gen[s] + 0.8 * rng.normal(size=len(SKILL_KEYS))
        z += _skill_vec(PROGRAM_SKILL_BIAS[program])
        aff = 0.5 * FT @ z + rng.normal(0, .7, len(tags_all))
        for t in PROGRAM_TAGS[program]:
            aff[tag_idx[t]] += .6
        for t in GOAL_TAGS[goal]:
            aff[tag_idx[t]] += .35
        aff = (aff - aff.mean()) / (aff.std() + 1e-9)
        interests = [tags_all[i] for i in np.argsort(-aff)[:3]]
        # Foundation and core grades.
        for i, (code, _, _) in enumerate(foundation + cores):
            upper = code.startswith(("CS3", "CS4"))
            if rng.random() < (0.45 if (year == 3 and upper) else 0.06):
                continue
            gp = 2.95 + 0.55 * F[i] @ z - difficulty[i] + rng.normal(0, .3)
            G[s, i] = GRADE_GRID[np.abs(GRADE_GRID - np.clip(gp, 0, 4)).argmin()]
        # Elective choices driven by interest, quality and goal.
        im = np.array([np.mean([aff[tag_idx[t]] for t in tags]) for _, _, tags in elec])
        ga = np.array([goal_affinity(goal, tags) for _, _, tags in elec])
        logits = 1.3 * im + 0.5 * quality + 0.6 * ga
        p = np.exp(logits - logits.max())
        p /= p.sum()
        k = int(rng.integers(2, 5) if year == 3 else rng.integers(4, 8))
        for e in rng.choice(len(elec), size=k, replace=False, p=p):
            i = col_idx[elec[e][0]]
            gp = 2.95 + 0.55 * F[i] @ z + 0.15 * im[e] - difficulty[i] + rng.normal(0, .3)
            gp = GRADE_GRID[np.abs(GRADE_GRID - np.clip(gp, 0, 4)).argmin()]
            G[s, i] = gp
            r = (6.3 + 1.3 * im[e] + 0.5 * (gp - 3) + quality[e] + 0.7 * ga[e]
                 - (0.8 * (difficulty[i] - difficulty.mean()) if year == 3 else 0) + rng.normal(0, .8))
            R[s, e] = float(np.clip(np.round(r), 1, 10))
        students.append({"id": f"S{s:04d}", "program": program, "goal": goal, "year": year,
                         "interests": interests, "affinity": aff})
    meta = {}
    for e, (code, w, tags) in enumerate(elec):
        i = col_idx[code]
        style = style_of(tags)
        meta[code] = {"workload": round(float(np.clip(5 + 4 * style + 3 * math_w[i] + quality[e] * .8 + 1.5, 4, 14)), 1),
                      "difficulty": float(difficulty[i]), "style": style}
    return Cohort(columns, [c[0] for c in elec], F, G, R, students, meta), tags_all
