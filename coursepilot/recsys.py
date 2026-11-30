"""CourseHub: ten recommender engines, a weighted hybrid, transcript-based grade
prediction and improvement planning.

Engines
  content      Content-based TF-IDF + topic match (the original CoursePilot ranker)
  user_cf      User-based collaborative filtering (kNN over grades, ratings, interests)
  item_cf      Item-based collaborative filtering (adjusted-cosine course similarity)
  mf           Collective matrix factorisation (ALS over grades + ratings, fold-in)
  transcript   Transcript-driven grade prediction (skill aptitude + CF grade models)
  context      Context-aware (contextual pre-filtering by goal/year + workload/style fit)
  knowledge    Knowledge/constraint-based (prerequisites + stated requirements)
  popularity   Popularity (Bayesian weighted rating)
  demographic  Demographic (ratings of students in the same programme)
  session      Session-based (similar to courses viewed in this browser session)
  hybrid       Weighted hybrid after a knowledge-based eligibility cascade
"""
from dataclasses import dataclass, field
import math
import time
import warnings
import numpy as np
from scipy.optimize import nnls
from .catalogue import eligibility
from .cohort import GOALS, GRADE_GRID, PROGRAMS, build_cohort, goal_affinity
from .engine import Profile, Recommender
from .skills import (SKILL_KEYS, SKILL_LABELS, letter, skills_for_tags, style_of)
from .transcript import resolve_rows

ENGINES = [
    {"key": "content", "name": "Content-based", "short": "Matches your interests",
     "how": "TF-IDF cosine between your goal text/interests and course descriptions, blended with explicit topic overlap (0.75 / 0.25)."},
    {"key": "user_cf", "name": "User-based collaborative", "short": "Students like you loved",
     "how": "Finds the 120 most similar students (Pearson-style similarity on standardised grades and ratings, plus interest cosine) and averages their mean-centred ratings."},
    {"key": "item_cf", "name": "Item-based collaborative", "short": "Because of courses you did well in",
     "how": "Adjusted-cosine similarity between courses computed from co-enrolled students; your strongest courses vote for similar electives."},
    {"key": "mf", "name": "Matrix factorisation", "short": "Latent taste match",
     "how": "Collective ALS factorisation (8 latent factors) over a joint grade+rating matrix. Your transcript is folded in to estimate your latent vector, so it works even before you rate anything."},
    {"key": "transcript", "name": "Transcript / grade prediction", "short": "Where you'll score highest",
     "how": "Predicts your grade in every elective from your transcript: skill-aptitude model + user-kNN + item-kNN + MF, blended with inverse-error weights learnt on held-out students."},
    {"key": "context", "name": "Context-aware", "short": "Fits your goal and semester",
     "how": "Contextual pre-filtering: ratings only from students who shared your career goal and year, then post-filtered by weekly workload and hands-on/theory fit."},
    {"key": "knowledge", "name": "Knowledge / constraint-based", "short": "Meets your requirements",
     "how": "Hard prerequisite rules from the catalogue, then the share of your stated requirements (areas, difficulty, workload, goal) each course satisfies."},
    {"key": "popularity", "name": "Popularity", "short": "Top rated electives",
     "how": "Bayesian weighted rating WR = v/(v+m)·R + m/(v+m)·C so courses with few reviews do not dominate."},
    {"key": "demographic", "name": "Demographic", "short": "Popular in your programme",
     "how": "Bayesian average rating among students enrolled in the same degree programme."},
    {"key": "session", "name": "Session-based", "short": "Because you viewed",
     "how": "Recency-weighted similarity (content + collaborative) to the courses you opened in this session."},
]
DEFAULT_WEIGHTS = {"content": .20, "user_cf": .14, "item_cf": .08, "mf": .10, "transcript": .22,
                   "context": .10, "knowledge": .06, "popularity": .05, "demographic": .03, "session": .02}
WORKLOAD_TARGET = {"light": 6.0, "balanced": 8.5, "heavy": 11.0}
SKILL_RESOURCES = {
    "programming": [("CS50x (Harvard)", "https://cs50.harvard.edu/x/"), ("Exercism practice tracks", "https://exercism.org")],
    "mathematics": [("Khan Academy: Linear Algebra", "https://www.khanacademy.org/math/linear-algebra"),
                    ("MIT OCW 18.06 Linear Algebra", "https://ocw.mit.edu/courses/18-06-linear-algebra-spring-2010/"),
                    ("Khan Academy: Statistics & Probability", "https://www.khanacademy.org/math/statistics-probability")],
    "algorithms": [("MIT OCW 6.006 Introduction to Algorithms", "https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/"),
                   ("LeetCode problem sets", "https://leetcode.com")],
    "systems": [("Nand2Tetris", "https://www.nand2tetris.org"), ("OSTEP (free OS textbook)", "https://pages.cs.wisc.edu/~remzi/OSTEP/")],
    "data": [("SQLBolt interactive SQL", "https://sqlbolt.com"), ("CMU 15-445 Database Systems", "https://15445.courses.cs.cmu.edu")],
    "ai": [("Machine Learning Specialization (Coursera)", "https://www.coursera.org/specializations/machine-learning-introduction"),
           ("fast.ai Practical Deep Learning", "https://course.fast.ai")],
    "security": [("TryHackMe guided labs", "https://tryhackme.com"), ("Professor Messer Network+/Security+", "https://www.professormesser.com")],
    "software": [("MIT Missing Semester", "https://missing.csail.mit.edu"), ("Refactoring Guru design patterns", "https://refactoring.guru")],
    "design": [("Laws of UX", "https://lawsofux.com"), ("Google UX Design Certificate", "https://www.coursera.org/professional-certificates/google-ux-design")],
    "business": [("YC Startup School", "https://www.startupschool.org"), ("Khan Academy: Economics & Finance", "https://www.khanacademy.org/economics-finance-domain")],
}
SKILL_TACTICS = {
    "programming": "Write code daily: re-implement lab tasks from scratch without notes and add tests.",
    "mathematics": "Re-derive key results by hand and do 10 practice problems per topic before reading solutions.",
    "algorithms": "Solve two problems a day, explain complexity aloud, and revisit recursion and graph basics.",
    "systems": "Trace programs at the memory/process level; build tiny shells, allocators or schedulers.",
    "data": "Practise SQL joins/aggregations daily and normalise a schema for a real project.",
    "ai": "Implement linear/logistic regression and a small neural net from scratch before using libraries.",
    "security": "Do hands-on labs weekly; capture traffic with Wireshark and explain each protocol layer.",
    "software": "Use Git, code reviews and unit tests on a team project; refactor one module per week.",
    "design": "Write a one-page summary after each lecture and present it; seek feedback on clarity.",
    "business": "Analyse one real company case per week; practise estimation and stakeholder framing.",
}
SHRINK = 0.7


@dataclass
class State:
    z: np.ndarray
    skills: np.ndarray
    evidence: np.ndarray
    cgpa: float | None
    credits: float
    completed: set
    inferred: set
    rows: list
    query: str = ""
    interests: dict = field(default_factory=dict)
    goal: str = "industry"
    program: str = "BS CS"
    year: int = 4
    workload: str = "balanced"
    style: float = 0.5
    challenge: str = "balanced"
    ratings: dict = field(default_factory=dict)
    recent: list = field(default_factory=list)
    in_progress: set = field(default_factory=set)
    other_rows: list = field(default_factory=list)


def _als(Z, mask, k=8, lam=2.5, iters=10, seed=11):
    rng = np.random.default_rng(seed)
    n, m = Z.shape
    P, Q = rng.normal(0, .1, (n, k)), rng.normal(0, .1, (m, k))
    I = lam * np.eye(k)
    for _ in range(iters):
        for u in range(n):
            o = mask[u]
            if o.any():
                Qo = Q[o]
                P[u] = np.linalg.solve(Qo.T @ Qo + I, Qo.T @ Z[u, o])
        for i in range(m):
            o = mask[:, i]
            if o.any():
                Po = P[o]
                Q[i] = np.linalg.solve(Po.T @ Po + I, Po.T @ Z[o, i])
    return P, Q, lam


class Model:
    """All learnt artefacts for one subset of the simulated cohort."""

    def __init__(self, hub, idx):
        c = hub.cohort
        self.hub = hub
        M = np.hstack([c.G[idx], c.R[idx]])
        self.mask = ~np.isnan(M)
        C = hub.C
        with np.errstate(all="ignore"):
            mu = np.nanmean(M, 0)
            sd = np.nanstd(M, 0)
        mu = np.where(np.isnan(mu), np.r_[np.full(C, 2.9), np.full(hub.E, 6.5)], mu)
        sd = np.maximum(np.nan_to_num(sd, nan=.6), .3)
        self.mu, self.sd = mu, sd
        self.Z = np.where(self.mask, (np.nan_to_num(M) - mu) / sd, 0.0)
        self.students = [c.students[i] for i in idx]
        self.goals = np.array([s["goal"] for s in self.students])
        self.years = np.array([s["year"] for s in self.students])
        A = np.vstack([s["affinity"] for s in self.students])
        self.A = A / (np.linalg.norm(A, axis=1, keepdims=True) + 1e-9)
        # Matrix factorisation.
        _, self.Q, self.lam = _als(self.Z, self.mask)
        # Item-item adjusted cosine with significance shrinkage.
        Z0, Mf = self.Z, self.mask.astype(float)
        num = Z0.T @ Z0
        sq = (Z0 ** 2).T @ Mf
        den = np.sqrt(sq * sq.T) + 1e-9
        co = Mf.T @ Mf
        S = num / den * (co / (co + 10))
        np.fill_diagonal(S, 0)
        self.S = S
        # Popularity (Bayesian weighted rating).
        R = c.R[idx]
        votes = (~np.isnan(R)).sum(0)
        with np.errstate(all="ignore"):
            Rm = np.nanmean(R, 0)
        Cm = float(np.nanmean(R))
        Rm = np.where(np.isnan(Rm), Cm, Rm)
        m = float(np.median(votes))
        self.votes, self.R_mean, self.C_mean, self.m = votes, Rm, Cm, m
        self.wr = votes / (votes + m) * Rm + m / (votes + m) * Cm
        self.rating_hist = np.vstack([np.histogram(R[:, e][~np.isnan(R[:, e])], bins=np.arange(.5, 11))[0]
                                      for e in range(hub.E)])
        # Demographic / contextual group means.
        self.group = {}
        for key, values in (("program", PROGRAMS), ("goal", GOALS), ("year", [3, 4])):
            for v in values:
                rows = np.array([s[key] == v for s in self.students])
                sub = R[rows]
                n = (~np.isnan(sub)).sum(0)
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    mean = np.nan_to_num(np.nanmean(sub, 0), nan=Cm)
                self.group[(key, v)] = ((n * mean + 8 * self.wr) / (n + 8), n)
        # Cohort mean skill profile (same estimator as for a real transcript).
        fc = hub.fc_cols
        G = c.G[idx][:, fc]
        gm = ~np.isnan(G)
        G0 = np.nan_to_num(G)
        Ffc = c.F[fc]
        smean = np.nanmean(np.where(gm, G, np.nan), 1)
        sk = (G0 @ Ffc + SHRINK * smean[:, None]) / (gm @ Ffc + SHRINK)
        self.skill_mean = sk.mean(0)

    # ----- collaborative predictors (all return standardised predictions per column)
    def user_knn(self, st, top=120, subset=None):
        obs = ~np.isnan(st.z)
        parts, weights = [], []
        if obs.any():
            zo = st.z[obs]
            Zo, Mo = self.Z[:, obs], self.mask[:, obs]
            num = Zo @ zo
            du = np.sqrt((Mo * zo ** 2).sum(1))
            dv = np.sqrt((Zo ** 2).sum(1))
            n = Mo.sum(1)
            parts.append(num / (du * dv + 1e-9) * n / (n + 5))
            weights.append(1.0)
        if st.interests:
            tags = self.hub.tags
            b = np.array([st.interests.get(t, 0.0) for t in tags], float)
            b = b - b.mean()
            b /= np.linalg.norm(b) + 1e-9
            parts.append(self.A @ b)
            weights.append(0.6)
        if not parts:
            return np.zeros(self.Z.shape[1]), np.zeros(self.Z.shape[1], int), False
        sim = sum(p * w for p, w in zip(parts, weights)) / sum(weights)
        if subset is not None:
            sim = np.where(subset, sim, -1.0)
        nb = np.argsort(-sim)[:top]
        nb = nb[sim[nb] > 0]
        if not len(nb):
            return np.zeros(self.Z.shape[1]), np.zeros(self.Z.shape[1], int), False
        w = sim[nb][:, None] * self.mask[nb]
        pred = (w * self.Z[nb]).sum(0) / (w.sum(0) + 0.5)
        return pred, self.mask[nb].sum(0), True

    def item_knn(self, st, top=20):
        obs = np.where(~np.isnan(st.z))[0]
        m = self.Z.shape[1]
        if not len(obs):
            return np.zeros(m), np.full(m, -1), False
        S = np.clip(self.S[:, obs], 0, None)
        if len(obs) > top:
            cut = -np.partition(-S, top - 1, axis=1)[:, top - 1:top]
            S = np.where(S >= cut, S, 0)
        zu = st.z[obs]
        pred = (S @ zu) / (S.sum(1) + 0.5)
        contrib = S * zu
        best = obs[np.argmax(contrib, 1)]
        best = np.where(contrib.max(1) > 0, best, -1)
        return pred, best, True

    def mf(self, st):
        obs = ~np.isnan(st.z)
        if not obs.any():
            return np.zeros(self.Z.shape[1]), False
        Qo = self.Q[obs]
        p = np.linalg.solve(Qo.T @ Qo + self.lam * np.eye(Qo.shape[1]), Qo.T @ st.z[obs])
        return self.Q @ p, True

    def to_units(self, zpred):
        return self.mu + self.sd * zpred


class CourseHub:
    def __init__(self, n_students=600, seed=7, evaluate=True):
        t0 = time.perf_counter()
        self.content = Recommender()
        self.courses = self.content.courses
        self.by_code = self.content.by_code
        self.cohort, self.tags = build_cohort(self.courses, n_students, seed)
        self.columns = self.cohort.columns
        self.col = {c: i for i, c in enumerate(self.columns)}
        self.electives = self.cohort.electives
        self.eidx = {c: i for i, c in enumerate(self.electives)}
        self.C, self.E = len(self.columns), len(self.electives)
        self.fc_cols = [i for i, c in enumerate(self.columns) if c not in self.eidx]
        self.content_idx = {c["code"]: i for i, c in enumerate(self.courses)}
        mat = self.content.matrix
        self.content_sim = (mat @ mat.T).toarray()
        np.fill_diagonal(self.content_sim, 0)
        self.model = Model(self, np.arange(n_students))
        self._course_meta()
        self.grade_weights = {"skill": .4, "user": .2, "item": .15, "mf": .25}
        self.grade_rmse = 0.45
        self.evaluation = None
        if evaluate:
            self.evaluation = self.evaluate()
        self.build_seconds = round(time.perf_counter() - t0, 2)

    # ------------------------------------------------------------------ metadata
    def _course_meta(self):
        m = self.model
        gmeans = {c: float(m.mu[i]) for c, i in self.col.items()}
        emeans = np.array([gmeans[c] for c in self.electives])
        order = np.argsort(np.argsort(-emeans))  # 0 = easiest
        self.meta = {}
        for c in self.courses:
            code = c["code"]
            d = {"skills": skills_for_tags(c["tags"]), "style": style_of(c["tags"]),
                 "mean_grade": gmeans.get(code), "credits_assumed": 1 if code.startswith("CL") else 3}
            if code in self.eidx:
                e = self.eidx[code]
                i = self.col[code]
                grades = self.cohort.G[:, i]
                grades = grades[~np.isnan(grades)]
                d.update({
                    "rating": round(float(m.R_mean[e]), 1), "votes": int(m.votes[e]),
                    "weighted_rating": round(float(m.wr[e]), 2),
                    "workload": self.cohort.meta[code]["workload"],
                    "difficulty": int(1 + order[e] * 5 // self.E),
                    "rating_hist": m.rating_hist[e].tolist(),
                    "grade_hist": {letter(g): int((grades == g).sum()) for g in GRADE_GRID[::-1]},
                    "enrolled": int(len(grades)),
                })
            elif code in self.col:
                grades = self.cohort.G[:, self.col[code]]
                grades = grades[~np.isnan(grades)]
                d.update({"grade_hist": {letter(g): int((grades == g).sum()) for g in GRADE_GRID[::-1]},
                          "enrolled": int(len(grades)), "difficulty": None})
            self.meta[code] = d
        pop_rank = np.argsort(-m.wr)
        for r, e in enumerate(pop_rank, 1):
            self.meta[self.electives[e]]["rank"] = r

    def catalogue(self):
        out = []
        for c in self.courses:
            out.append({k: c[k] for k in ("code", "title", "description", "category", "tags",
                                           "prerequisite_raw", "prerequisite_groups", "source_page", "source_url")}
                       | {"meta": self.meta[c["code"]]})
        return {"courses": out, "engines": ENGINES, "default_weights": DEFAULT_WEIGHTS,
                "tags": self.tags, "programs": list(PROGRAMS), "goals": list(GOALS),
                "skills": [{"key": k, "label": SKILL_LABELS[k]} for k in SKILL_KEYS],
                "cohort": {"students": len(self.cohort.students), "ratings": int((~np.isnan(self.cohort.R)).sum()),
                           "grades": int((~np.isnan(self.cohort.G)).sum()), "simulated": True},
                "dataset_version": self.content.version}

    # ------------------------------------------------------------------ state
    def build_state(self, transcript=(), profile=None, ratings=None, recent=(), model=None):
        model = model or self.model
        profile = profile or {}
        all_rows = resolve_rows(list(transcript), self.by_code)
        rows = [r for r in all_rows if r["status"] == "graded"]
        other_rows = [r for r in all_rows if r["status"] != "graded"]
        in_progress = {r["course_id"] for r in other_rows if r["status"] == "in_progress" and r["course_id"]}
        z = np.full(self.C + self.E, np.nan)
        num, den = np.zeros(len(SKILL_KEYS)), np.zeros(len(SKILL_KEYS))
        credit_total = sum(r["credits"] for r in rows)
        cgpa = sum(r["credits"] * r["points"] for r in rows) / credit_total if credit_total else None
        completed, inferred = set(), set()
        for r in rows:
            cid = r["course_id"]
            if cid and r["points"] >= 1.0:
                completed.add(cid)
            if cid in self.col:
                i = self.col[cid]
                z[i] = (r["points"] - model.mu[i]) / model.sd[i]
            for k, w in r["skills"].items():
                j = SKILL_KEYS.index(k)
                num[j] += r["credits"] / 3 * w * r["points"]
                den[j] += r["credits"] / 3 * w
        completed |= {r["course_id"] for r in other_rows if r["status"] == "passed" and r["course_id"]}
        for code in list(completed):
            lab = "CL" + code[2:]
            if code.startswith("CS") and lab in self.by_code and lab not in completed:
                completed.add(lab)
                inferred.add(lab)
        prior = cgpa if cgpa is not None else float(model.skill_mean.mean())
        skills = (num + SHRINK * prior) / (den + SHRINK) if rows else model.skill_mean.copy()
        ratings = {c: float(v) for c, v in (ratings or {}).items() if c in self.eidx and 1 <= float(v) <= 10}
        for c, v in ratings.items():
            j = self.C + self.eidx[c]
            z[j] = (v - model.mu[j]) / model.sd[j]
        interests = {t: float(w) for t, w in (profile.get("interests") or {}).items() if t in self.tags and 0 < float(w) <= 5}
        return State(z=z, skills=skills, evidence=den, cgpa=cgpa, credits=credit_total, completed=completed,
                     inferred=inferred, rows=rows, query=str(profile.get("query") or "")[:5000],
                     interests=interests, goal=profile.get("goal") if profile.get("goal") in GOALS else "industry",
                     program=profile.get("program") if profile.get("program") in PROGRAMS else "BS CS",
                     year=4 if str(profile.get("year", 4)) == "4" else 3,
                     workload=profile.get("workload") if profile.get("workload") in WORKLOAD_TARGET else "balanced",
                     style=float(np.clip(float(profile.get("style", .5)), 0, 1)),
                     challenge=profile.get("challenge") if profile.get("challenge") in ("easy", "balanced", "challenging") else "balanced",
                     ratings=ratings, recent=[c for c in recent if c in self.by_code][-10:],
                     in_progress=in_progress, other_rows=other_rows)

    def eligibility(self, code, st):
        """Catalogue rules, treating courses you are taking now as done for prerequisites."""
        if code in st.in_progress:
            return False, "You're taking this course now"
        return eligibility(self.by_code[code], st.completed | st.in_progress)

    # ------------------------------------------------------------------ engines
    def engine_scores(self, st, model=None):
        """Raw engine values for every elective plus explanation material."""
        m = model or self.model
        E, C = self.E, self.C
        gcols = np.array([self.col[c] for c in self.electives])
        rcols = C + np.arange(E)
        out, info, active = {}, {}, {}

        # Content-based
        prof = Profile(st.query, st.interests, [])
        q = self.content.profile_vector(prof)
        idx = np.array([self.content_idx[c] for c in self.electives])
        tf = np.clip((self.content.matrix[idx] @ q.T).toarray().ravel(), 0, 1)
        tot = sum(st.interests.values())
        topic = np.array([sum(st.interests.get(t, 0) for t in self.by_code[c]["tags"]) / tot if tot else 0
                          for c in self.electives])
        alpha = .75 if st.interests else 1.0
        out["content"] = alpha * tf + (1 - alpha) * topic
        active["content"] = bool(q.nnz or st.interests)
        terms = self.content.terms
        info["content_terms"] = []
        for k, i in enumerate(idx):
            contrib = self.content.matrix[i].multiply(q).tocsr()
            order = np.argsort(-contrib.data)[:4]
            info["content_terms"].append([str(terms[contrib.indices[j]]) for j in order])

        # Collaborative
        uz, ucount, uok = m.user_knn(st)
        iz, ibest, iok = m.item_knn(st)
        mz, mok = m.mf(st)
        uu, iu, mu_ = m.to_units(uz), m.to_units(iz), m.to_units(mz)
        out["user_cf"], active["user_cf"] = uu[rcols], uok
        out["item_cf"], active["item_cf"] = iu[rcols], iok
        out["mf"], active["mf"] = mu_[rcols], mok
        info["user_count"] = ucount[rcols]
        info["item_best"] = ibest[rcols]

        # Transcript grade prediction
        p_skill = m.mu[gcols] + self.cohort.F[gcols] @ (st.skills - m.skill_mean)
        preds = {"skill": p_skill, "user": uu[gcols], "item": iu[gcols], "mf": mu_[gcols]}
        has_transcript = bool(st.rows)
        if has_transcript:
            w = self.grade_weights
            grade = sum(w[k] * preds[k] for k in w) / sum(w.values())
        else:
            grade = m.mu[gcols].copy()
        out["transcript"] = np.clip(grade, 0, 4)
        active["transcript"] = True
        info["grade_parts"] = {k: np.clip(v, 0, 4) for k, v in preds.items()}

        # Context-aware: contextual pre-filtering (only students sharing the goal, then
        # the same year where possible) followed by user-kNN inside that context.
        gmean, _ = m.group[("goal", st.goal)]
        ymean, _ = m.group[("year", st.year)]
        subset = (m.goals == st.goal) & (m.years == st.year)
        if subset.sum() < 30:
            subset = m.goals == st.goal
        cz, ccount, cok = m.user_knn(st, top=60, subset=subset)
        ctx_cf = m.to_units(cz)[rcols]
        prior = .7 * gmean + .3 * ymean
        cc = ccount[rcols]
        ctx_rating = (cc * ctx_cf + 3 * prior) / (cc + 3) if cok else prior
        work = np.array([self.cohort.meta[c]["workload"] for c in self.electives])
        sty = np.array([self.cohort.meta[c]["style"] for c in self.electives])
        wfit = np.exp(-((work - WORKLOAD_TARGET[st.workload]) / 3) ** 2)
        sfit = 1 - np.abs(sty - st.style)
        out["context"] = .7 * (ctx_rating - 1) / 9 + .15 * wfit + .15 * sfit
        active["context"] = True
        info["ctx_rating"], info["wfit"], info["sfit"] = ctx_rating, wfit, sfit

        # Knowledge-based soft constraints
        diff = np.array([self.meta[c]["difficulty"] for c in self.electives])
        lo, hi = {"easy": (1, 2), "balanced": (2, 4), "challenging": (3, 5)}[st.challenge]
        kn, kreasons = [], []
        for e, c in enumerate(self.electives):
            tags = self.by_code[c]["tags"]
            checks = [("Difficulty within your comfort zone", lo <= diff[e] <= hi),
                      ("Workload within your weekly budget", work[e] <= WORKLOAD_TARGET[st.workload] + 2),
                      ("Aligned with your career goal", goal_affinity(st.goal, tags) > 0)]
            if st.interests:
                checks.insert(0, ("Covers an area you asked for", bool(set(tags) & st.interests.keys())))
            kn.append(sum(ok for _, ok in checks) / len(checks))
            kreasons.append(checks)
        out["knowledge"], active["knowledge"] = np.array(kn), True
        info["knowledge"] = kreasons

        # Popularity & demographic
        out["popularity"], active["popularity"] = m.wr.copy(), True
        dmean, dn = m.group[("program", st.program)]
        out["demographic"], active["demographic"] = dmean, True
        info["demo_n"] = dn

        # Session-based
        sess = np.zeros(E)
        best_recent = [None] * E
        if st.recent:
            weights = 0.6 ** np.arange(len(st.recent))[::-1]
            for wgt, r in zip(weights, st.recent):
                cs = self.content_sim[self.content_idx[r], idx]
                rc = C + self.eidx[r] if r in self.eidx else self.col.get(r)
                cf = np.clip(m.S[rc, rcols], 0, None) if rc is not None else 0
                s = wgt * (.5 * cs + .5 * cf)
                for e in np.where(s > sess)[0]:
                    best_recent[e] = r
                sess = np.maximum(sess, s)
        out["session"], active["session"] = sess, bool(st.recent)
        info["session_best"] = best_recent
        return out, info, active

    def grade_interval(self, st):
        n = len([r for r in st.rows if r["course_id"] in self.col])
        return self.grade_rmse * (1 + 1 / (1 + n / 4))

    # ------------------------------------------------------------------ recommend
    def recommend(self, transcript=(), profile=None, ratings=None, recent=(), weights=None, k=12):
        t0 = time.perf_counter()
        st = self.build_state(transcript, profile, ratings, recent)
        raw, info, active = self.engine_scores(st)
        weights = {key: max(0.0, float((weights or {}).get(key, DEFAULT_WEIGHTS[key]))) for key in DEFAULT_WEIGHTS}
        eligible = []
        locked = []
        for e, c in enumerate(self.electives):
            ok, reason = self.eligibility(c, st)
            (eligible if ok else locked).append((e, reason))
        el_idx = np.array([e for e, _ in eligible], int)
        norm = {}
        for key, v in raw.items():
            sub = v[el_idx] if len(el_idx) else v
            lo, hi = (sub.min(), sub.max()) if len(sub) else (0, 0)
            norm[key] = (v - lo) / (hi - lo) if active[key] and hi - lo > 1e-9 else np.zeros_like(v)
            active[key] = active[key] and hi - lo > 1e-9
        wsum = sum(weights[kk] for kk in weights if active[kk]) or 1.0
        hybrid = sum(weights[kk] * norm[kk] for kk in weights if active[kk]) / wsum
        spread = self.grade_interval(st)
        courses = {}
        for e, c in enumerate(self.electives):
            g = float(raw["transcript"][e])
            p_a = 0.5 * (1 - math.erf((3.5 - g) / (spread * math.sqrt(2))))
            ib = info["item_best"][e]
            because = self.columns[ib] if 0 <= ib < self.C else (self.electives[ib - self.C] if ib >= self.C else None)
            reasons = {
                "content": ("Matching terms: " + ", ".join(info["content_terms"][e])) if info["content_terms"][e]
                else ("Topic overlap with your interests" if raw["content"][e] > 0 else "No overlap with your stated interests"),
                "user_cf": f"{int(info['user_count'][e])} similar students → predicted ★ {raw['user_cf'][e]:.1f}",
                "item_cf": (f"Because of {self._title(because)} → ★ {raw['item_cf'][e]:.1f}" if because else "Not enough history yet"),
                "mf": f"Latent factor prediction ★ {raw['mf'][e]:.1f}",
                "transcript": f"Predicted grade {letter(g)} ({g:.2f}/4)",
                "context": f"★ {info['ctx_rating'][e]:.1f} among '{st.goal}' students · workload fit {info['wfit'][e]:.0%} · style fit {info['sfit'][e]:.0%}",
                "knowledge": "; ".join(("✓ " if ok else "✗ ") + label for label, ok in info["knowledge"][e]),
                "popularity": f"Weighted ★ {raw['popularity'][e]:.2f} from {self.meta[c]['votes']} votes",
                "demographic": f"★ {raw['demographic'][e]:.1f} among {st.program} students ({int(info['demo_n'][e])} votes)",
                "session": (f"Similar to {self._title(info['session_best'][e])}" if info["session_best"][e] else "No viewing history yet"),
            }
            courses[c] = {
                "hybrid": float(hybrid[e]),
                "scores": {kk: float(norm[kk][e]) for kk in raw},
                "raw": {kk: float(raw[kk][e]) for kk in raw},
                "contrib": {kk: float(weights[kk] * norm[kk][e] / wsum) if active[kk] else 0.0 for kk in raw},
                "reasons": reasons,
                "grade": {"points": round(g, 2), "letter": letter(g), "low": letter(max(0, g - spread)),
                          "high": letter(min(4, g + spread)), "p_a_range": round(p_a, 3),
                          "parts": {kk: round(float(v[e]), 2) for kk, v in info["grade_parts"].items()}},
                "eligible": False, "lock_reason": None,
            }
        for e, _ in eligible:
            courses[self.electives[e]]["eligible"] = True
        for e, reason in locked:
            courses[self.electives[e]]["lock_reason"] = reason
        el_codes = [self.electives[e] for e in el_idx]
        lists = {}
        for key in raw:
            if active[key]:
                lists[key] = sorted(el_codes, key=lambda c: (-courses[c]["scores"][key], -courses[c]["hybrid"]))[:k]
        lists["hybrid"] = sorted(el_codes, key=lambda c: -courses[c]["hybrid"])[:k]
        lists["top_rated"] = [self.electives[e] for e in np.argsort(-self.model.wr)][:k]
        lists["score_highest"] = sorted(el_codes, key=lambda c: (-courses[c]["grade"]["points"], -courses[c]["hybrid"]))[:k]
        return {"courses": courses, "lists": lists, "active": {kk: bool(v) for kk, v in active.items()}, "weights": weights,
                "profile": self.profile_summary(st), "improvement": self.improvement(st, courses),
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}

    def _title(self, code):
        if code in self.by_code:
            return self.by_code[code]["title"]
        from .skills import FOUNDATION_COURSES
        return next((f["title"] for f in FOUNDATION_COURSES if f["code"] == code), code)

    # ------------------------------------------------------------------ analysis
    def profile_summary(self, st):
        skills = []
        for j, k in enumerate(SKILL_KEYS):
            contributors = sorted([(r["skills"].get(k, 0), r) for r in st.rows if r["skills"].get(k, 0) >= .25],
                                  key=lambda x: -x[0] * x[1]["credits"])
            skills.append({"key": k, "label": SKILL_LABELS[k], "score": round(float(st.skills[j]), 2),
                           "evidence": round(float(st.evidence[j]), 2),
                           "cohort": round(float(self.model.skill_mean[j]), 2),
                           "courses": [{"title": r["title"], "grade": r["grade"], "points": r["points"]}
                                       for _, r in contributors[:6]]})
        return {"has_transcript": bool(st.rows), "cgpa": round(st.cgpa, 2) if st.cgpa is not None else None,
                "credits": st.credits, "rows": st.rows, "skills": skills,
                "completed": sorted(st.completed), "inferred_labs": sorted(st.inferred),
                "other_rows": st.other_rows, "in_progress": sorted(st.in_progress),
                "not_fast": sum(1 for r in st.other_rows if r["status"] == "not_fast"),
                "goal": st.goal, "program": st.program, "year": st.year,
                "matched": sum(1 for r in st.rows if r["course_id"]), "unmapped": sum(1 for r in st.rows if not r["skills"])}

    def improvement(self, st, courses):
        if not st.rows:
            return {"has_transcript": False, "weak_skills": [], "strong_skills": [], "course_tips": [],
                    "failed": [], "unlock": [], "projection": None}
        cg = st.cgpa or 3.0
        target = max(min(cg, 3.67), 3.0)
        skill_rows = []
        for j, k in enumerate(SKILL_KEYS):
            skill_rows.append((k, float(st.skills[j]), float(st.evidence[j])))
        evidenced = [s for s in skill_rows if s[2] >= .5]
        weak = sorted([s for s in evidenced if s[1] < min(cg - .2, 3.2)], key=lambda s: s[1])[:4]
        strong = sorted([s for s in evidenced if s[1] >= max(cg + .1, 3.3)], key=lambda s: -s[1])[:3]
        ranked = sorted(courses, key=lambda c: -courses[c]["hybrid"])
        weak_out = []
        for k, score, ev in weak:
            j = SKILL_KEYS.index(k)
            low = [r for r in st.rows if r["skills"].get(k, 0) >= .3 and r["points"] < 2.67]
            affected = sorted(self.electives, key=lambda c: -self.cohort.F[self.col[c], j] * (1 + courses[c]["hybrid"]))
            affected = [c for c in affected if self.cohort.F[self.col[c], j] >= .2 and c not in st.completed][:5]
            weak_out.append({"key": k, "label": SKILL_LABELS[k], "score": round(score, 2), "target": round(target, 2),
                             "gap": round(target - score, 2), "low_courses": [{"title": r["title"], "grade": r["grade"]} for r in low[:5]],
                             "affects": [{"code": c, "title": self.by_code[c]["title"],
                                          "gain": round(float(self.cohort.F[self.col[c], j] * (target - score) * self.grade_weights["skill"]
                                                              / sum(self.grade_weights.values())), 2)} for c in affected],
                             "tactic": SKILL_TACTICS[k],
                             "resources": [{"name": n, "url": u} for n, u in SKILL_RESOURCES[k]]})
        tips = []
        for c in ranked[:10]:
            if not courses[c]["eligible"]:
                continue
            i = self.col[c]
            gaps = [(self.cohort.F[i, j] * (target - st.skills[j]), SKILL_KEYS[j]) for j in range(len(SKILL_KEYS))
                    if st.skills[j] < target]
            gaps.sort(reverse=True)
            if gaps and gaps[0][0] > .08:
                g = courses[c]["grade"]["points"]
                share = self.grade_weights["skill"] / sum(self.grade_weights.values())
                lift = sum(x for x, _ in gaps[:2]) * share
                tips.append({"code": c, "title": self.by_code[c]["title"], "now": letter(g),
                             "after": letter(min(4, g + lift)), "focus": [SKILL_LABELS[k] for _, k in gaps[:2]],
                             "text": f"Strengthen {' and '.join(SKILL_LABELS[k] for _, k in gaps[:2])} before taking it."})
        failed = []
        for r in st.rows:
            if r["points"] < 1.0:
                blocks = [c["code"] for c in self.courses if c["category"] == "elective"
                          and any(r["course_id"] in grp for grp in c["prerequisite_groups"])] if r["course_id"] else []
                failed.append({"title": r["title"], "code": r["code"], "grade": r["grade"],
                               "blocks": [{"code": b, "title": self.by_code[b]["title"]} for b in blocks]})
        unlock = []
        for c in ranked:
            info = courses[c]
            reason = info["lock_reason"] or ""
            if reason.startswith("Missing prerequisites"):
                unlock.append({"code": c, "title": self.by_code[c]["title"], "missing": reason.split(": ", 1)[1]})
        picks = sorted([c for c in courses if courses[c]["eligible"]], key=lambda c: -courses[c]["grade"]["points"])[:5]
        add = sum(courses[c]["grade"]["points"] * 3 for c in picks)
        proj = (cg * st.credits + add) / (st.credits + 3 * len(picks)) if picks else cg
        return {"has_transcript": True, "target": round(target, 2),
                "weak_skills": weak_out,
                "strong_skills": [{"key": k, "label": SKILL_LABELS[k], "score": round(s, 2)} for k, s, _ in strong],
                "course_tips": tips[:6], "failed": failed, "unlock": unlock[:6],
                "projection": {"current": round(cg, 2), "after": round(proj, 2), "picks": picks,
                               "credits_after": st.credits + 3 * len(picks)}}

    def course_detail(self, code, transcript=(), profile=None, ratings=None, recent=()):
        if code not in self.by_code:
            raise KeyError(code)
        i = self.content_idx[code]
        sims = np.argsort(-self.content_sim[i])
        like = [self.courses[j]["code"] for j in sims if self.courses[j]["category"] == "elective"
                and self.courses[j]["code"] != code][:10]
        also_liked, also_took = [], []
        m = self.model
        if code in self.eidx:
            rc = self.C + self.eidx[code]
            order = np.argsort(-m.S[rc, self.C:])
            also_liked = [self.electives[j] for j in order if m.S[rc, self.C + j] > 0][:10]
            took = ~np.isnan(self.cohort.G[:, self.col[code]])
            G = ~np.isnan(self.cohort.G[:, [self.col[c] for c in self.electives]])
            base = G.mean(0)
            lift = G[took].mean(0) / (base + 1e-9)
            lift[self.eidx[code]] = 0
            also_took = [{"code": self.electives[j], "lift": round(float(lift[j]), 2)} for j in np.argsort(-lift)[:8]]
        st = self.build_state(transcript, profile, ratings, recent)
        ok, reason = self.eligibility(code, st)
        skills = self.meta[code]["skills"]
        breakdown = [{"label": SKILL_LABELS[k], "weight": round(w, 2),
                      "you": round(float(st.skills[SKILL_KEYS.index(k)]), 2),
                      "cohort": round(float(m.skill_mean[SKILL_KEYS.index(k)]), 2)} for k, w in
                     sorted(skills.items(), key=lambda x: -x[1])]
        focus, target = [], None
        if st.rows:
            target = max(min(st.cgpa or 3.0, 3.67), 3.0)
            for k, w in sorted(skills.items(), key=lambda x: -x[1]):
                j = SKILL_KEYS.index(k)
                if w >= .15 and target - st.skills[j] > .05:
                    focus.append({"label": SKILL_LABELS[k], "you": round(float(st.skills[j]), 2),
                                  "weight": round(w, 2), "tactic": SKILL_TACTICS[k],
                                  "resources": [{"name": n, "url": u} for n, u in SKILL_RESOURCES[k]]})
        return {"code": code, "more_like_this": like, "also_liked": also_liked, "also_took": also_took,
                "eligible": ok, "eligibility": reason, "skill_breakdown": breakdown,
                "has_transcript": bool(st.rows), "focus": focus[:2],
                "target": round(target, 2) if target else None}

    # ------------------------------------------------------------------ evaluation
    def evaluate(self, weights=None, seed=3):
        t0 = time.perf_counter()
        rng = np.random.default_rng(seed)
        n = len(self.cohort.students)
        perm = rng.permutation(n)
        n_hold = n // 4
        hold, train = perm[:n_hold], perm[n_hold:]
        model = Model(self, train)
        cache = []
        for s in hold:
            meta = self.cohort.students[s]
            rows = []
            for i in self.fc_cols:
                g = self.cohort.G[s, i]
                if not np.isnan(g):
                    code = self.columns[i]
                    rows.append({"code": code, "title": self._title(code), "credits": 3, "grade": letter(g), "points": float(g)})
            prof = {"interests": {t: 3 for t in meta["interests"]}, "goal": meta["goal"],
                    "program": meta["program"], "year": meta["year"]}
            st = self.build_state(rows, prof, model=model)
            raw, info, active = self.engine_scores(st, model)
            true_g = self.cohort.G[s, [self.col[c] for c in self.electives]]
            true_r = self.cohort.R[s]
            cache.append((raw, info, true_g, true_r))
        half = len(cache) // 2
        # Grade predictor weights from the validation half (inverse MSE).
        def gerr(part, rows):
            e = [(c[1]["grade_parts"][part] - c[2])[~np.isnan(c[2])] for c in rows]
            return np.concatenate(e)
        # Stacked hybrid: non-negative least squares on the validation half.
        parts = ("skill", "user", "item", "mf")
        X, y = [], []
        for c in cache[:half]:
            ok = ~np.isnan(c[2])
            X.append(np.column_stack([c[1]["grade_parts"][p][ok] for p in parts]))
            y.append(c[2][ok])
        coef, _ = nnls(np.vstack(X), np.concatenate(y))
        if coef.sum() <= 0:
            coef = np.ones(len(parts))
        coef = coef / coef.sum()
        self.grade_weights = {p: round(float(w), 3) for p, w in zip(parts, coef)}
        for raw, info, _, _ in cache:
            raw["transcript"] = np.clip(sum(self.grade_weights[p] * info["grade_parts"][p] for p in self.grade_weights), 0, 4)
        test = cache[half:]
        grade_rows = []
        course_mean = model.mu[[self.col[c] for c in self.electives]]
        def report(name, errs):
            errs = np.concatenate(errs)
            return {"method": name, "rmse": round(float(np.sqrt(np.mean(errs ** 2))), 3),
                    "mae": round(float(np.mean(np.abs(errs))), 3), "n": int(len(errs))}
        gm = float(np.nanmean(self.cohort.G[train][:, [self.col[c] for c in self.electives]]))
        grade_rows.append(report("Global mean (baseline)", [(gm - c[2])[~np.isnan(c[2])] for c in test]))
        grade_rows.append(report("Course mean (baseline)", [(course_mean - c[2])[~np.isnan(c[2])] for c in test]))
        names = {"skill": "Skill-aptitude (transcript)", "user": "User-kNN CF", "item": "Item-kNN CF", "mf": "Matrix factorisation (ALS)"}
        for p, label in names.items():
            grade_rows.append(report(label, [(c[1]["grade_parts"][p] - c[2])[~np.isnan(c[2])] for c in test]))
        w = self.grade_weights
        blend_err = []
        for c in test:
            b = sum(w[p] * c[1]["grade_parts"][p] for p in w)
            blend_err.append((np.clip(b, 0, 4) - c[2])[~np.isnan(c[2])])
        grade_rows.append(report("Hybrid grade blend", blend_err))
        self.grade_rmse = grade_rows[-1]["rmse"]
        rating_rows = []
        rnames = {"popularity": "Popularity (weighted rating)", "demographic": "Demographic", "user_cf": "User-kNN CF",
                  "item_cf": "Item-kNN CF", "mf": "Matrix factorisation (ALS)"}
        for key, label in rnames.items():
            rating_rows.append(report(label, [(c[0][key] - c[3])[~np.isnan(c[3])] for c in test]))
        rating_rows.append(report("Context-aware (pre-filtered mean)", [(c[1]["ctx_rating"] - c[3])[~np.isnan(c[3])] for c in test]))
        self._eval_cache = test
        ranking = self.ranking_metrics(weights)
        return {"grade_prediction": grade_rows, "rating_prediction": rating_rows, "ranking": ranking,
                "grade_weights": self.grade_weights, "holdout_students": len(test), "train_students": len(train),
                "seconds": round(time.perf_counter() - t0, 2),
                "notes": ["All numbers come from a simulated cohort; they validate the pipeline, not real student outcomes.",
                          "Held-out students reveal only foundation/core grades, stated interests, goal and programme; elective grades and ratings are hidden.",
                          "Relevant = elective the held-out student took and rated ≥ 8/10. Rankings cover all 54 electives.",
                          "Grade-blend weights are fitted on a separate validation half of the held-out students."]}

    def ranking_metrics(self, weights=None, k=10):
        weights = {key: float((weights or {}).get(key, DEFAULT_WEIGHTS[key])) for key in DEFAULT_WEIGHTS}
        rng = np.random.default_rng(0)
        rows = {}
        methods = ["random", "popularity", "demographic", "content", "context", "knowledge",
                   "user_cf", "item_cf", "mf", "transcript", "hybrid"]
        for raw, info, true_g, true_r in self._eval_cache:
            rel = (~np.isnan(true_r)) & (np.nan_to_num(true_r) >= 8)
            if not rel.any():
                continue
            norm = {}
            for key, v in raw.items():
                rngv = v.max() - v.min()
                norm[key] = (v - v.min()) / rngv if rngv > 1e-9 else np.zeros_like(v)
            act = [kk for kk in weights if norm[kk].any() and weights[kk] > 0]
            hyb = sum(weights[kk] * norm[kk] for kk in act) / (sum(weights[kk] for kk in act) or 1)
            scores = dict(raw)
            scores["hybrid"] = hyb
            for mth in methods:
                if mth == "random":
                    s = rng.random(len(rel))
                else:
                    s = scores[mth] + rng.random(len(rel)) * 1e-9
                top = np.argsort(-s)[:k]
                hits = rel[top]
                dcg = sum(1 / math.log2(r + 2) for r, h in enumerate(hits) if h)
                idcg = sum(1 / math.log2(r + 2) for r in range(min(rel.sum(), k)))
                acc = rows.setdefault(mth, {"p": [], "r": [], "hr": [], "ndcg": []})
                acc["p"].append(hits.sum() / k)
                acc["r"].append(hits.sum() / rel.sum())
                acc["hr"].append(float(hits.any()))
                acc["ndcg"].append(dcg / idcg)
        label = {e["key"]: e["name"] for e in ENGINES} | {"random": "Random (baseline)", "hybrid": "Weighted hybrid"}
        return [{"method": label[mm], "key": mm, "precision": round(float(np.mean(v["p"])), 3),
                 "recall": round(float(np.mean(v["r"])), 3), "hit_rate": round(float(np.mean(v["hr"])), 3),
                 "ndcg": round(float(np.mean(v["ndcg"])), 3)} for mm, v in rows.items()]
