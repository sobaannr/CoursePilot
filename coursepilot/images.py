"""Live course artwork from Openverse (CC-licensed photos), cached on disk.

One search per topic (not per course) keeps traffic tiny; results are cached in
data/cache/images.json so later runs work offline. The browser falls back to a
seeded Picsum photo and finally to a generated SVG poster if anything fails.
"""
import hashlib
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from .catalogue import ROOT

CACHE = ROOT / "data" / "cache" / "images.json"
API = "https://api.openverse.org/v1/images/"
USER_AGENT = "CoursePilot/2.0 (educational course recommender demo)"

TAG_QUERY = {
    "algorithms": "code on screen", "artificial intelligence": "artificial intelligence robot",
    "bioinformatics": "dna helix", "blockchain": "bitcoin", "business analytics": "business dashboard",
    "cloud computing": "data center", "computer graphics": "3d render", "computer vision": "camera lens",
    "cybersecurity": "cyber security", "data engineering": "server room", "data science": "data visualization",
    "databases": "card catalog", "deep learning": "neural network", "design": "design sketch",
    "devops": "server rack", "finance": "stock market", "game development": "video game controller",
    "geospatial": "satellite earth", "human computer interaction": "touchscreen", "information retrieval": "library books",
    "internet of things": "arduino", "knowledge graphs": "network graph", "machine learning": "machine learning",
    "mathematics": "mathematics blackboard", "mlops": "supercomputer", "mobile development": "smartphone app",
    "natural language processing": "typewriter", "networks": "network cables", "programming": "programming code",
    "project management": "kanban board", "recommender systems": "bookshelf", "robotics": "robot",
    "signal processing": "oscilloscope", "simulation": "flight simulator", "software engineering": "software developer",
    "systems": "motherboard", "testing": "laptop code", "web development": "web design",
}
CODE_QUERY = {
    "CS4034": "online shopping", "CS4040": "satellite map", "CS4050": "audit office", "CS4052": "stock trading",
    "CS4061": "hacker", "CS4065": "padlock", "CS4069": "user interface", "CS4074": "user experience",
    "CS4086": "forest", "CS4088": "microphone", "CS4105": "padlock", "CS4115": "hard drive",
    "CS4044": "team meeting", "CS4057": "sticky notes", "CS4046": "video game", "CS4035": "3d render",
    "CS4090": "robot arm", "CS4083": "fiber optic", "CS4080": "server room", "CS4109": "data center",
    "CS4053": "movie theater", "CS4102": "network graph", "CS4049": "blockchain", "AI2002": "artificial intelligence",
    "CS1002": "programming code", "CS2001": "tree branches", "CS3001": "network switch", "CS3002": "padlock",
    "CS1005": "mathematics", "CS3005": "gears machine", "CS4031": "source code", "CS2009": "chess",
}


class ImageResolver:
    def __init__(self, courses):
        self.courses = courses
        self.lock = threading.Lock()
        self.results = {}
        self.status = "idle"
        if CACHE.exists():
            try:
                self.results = json.loads(CACHE.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.results = {}

    def query_for(self, course):
        return CODE_QUERY.get(course["code"]) or TAG_QUERY.get(course["tags"][0], "computer science")

    def _fetch(self, q):
        params = urllib.parse.urlencode({"q": q, "page_size": 20, "mature": "false", "category": "photograph"})
        req = urllib.request.Request(f"{API}?{params}", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        out = []
        for r in data.get("results", []):
            if not r.get("url") or r.get("mature"):
                continue
            out.append({"url": r["url"], "thumb": r.get("thumbnail") or r["url"], "w": r.get("width") or 0,
                        "h": r.get("height") or 0, "title": r.get("title") or "", "creator": r.get("creator") or "",
                        "license": (r.get("license") or "").upper() + (" " + r["license_version"] if r.get("license_version") else ""),
                        "license_url": r.get("license_url") or "", "landing": r.get("foreign_landing_url") or ""})
        return out

    def resolve(self):
        queries = sorted({self.query_for(c) for c in self.courses})
        pending = [q for q in queries if q not in self.results]
        if not pending:
            self.status = "done"
            return
        self.status = "resolving"
        failures = 0
        for q in pending:
            try:
                res = self._fetch(q)
                with self.lock:
                    self.results[q] = res
                self._save()
                failures = 0
            except Exception:
                failures += 1
                if failures >= 3:
                    break
            time.sleep(1.2)
        self.status = "done" if failures < 3 else "offline"

    def _save(self):
        try:
            with self.lock:
                payload = json.dumps(self.results, indent=1)
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(payload, encoding="utf-8")
        except OSError:
            pass

    def start(self):
        if os.environ.get("COURSEPILOT_OFFLINE"):
            self.status = "offline"
            return
        threading.Thread(target=self.resolve, daemon=True).start()

    @staticmethod
    def _dedupe(res):
        seen, out = set(), []
        for r in res:
            key = (r["title"] or r["url"]).lower()[:18]
            if key not in seen:
                seen.add(key)
                out.append(r)
        return out

    def mapping(self):
        out = {}
        with self.lock:
            used = set()
            for c in self.courses:
                q = self.query_for(c)
                res = self._dedupe(self.results.get(q) or [])
                if not res:
                    continue
                h = int(hashlib.md5(c["code"].encode()).hexdigest(), 16)
                # Relevance rank dominates; shape only gives a small bonus so that
                # tail results (often off-topic) are used last. Card images are
                # landscape (16:10), banners are wide.
                def score(i, r, want_tall):
                    if not r["w"] or not r["h"]:
                        return i + 6
                    ok = r["w"] >= r["h"] * 1.05 if want_tall else r["w"] >= r["h"] * 1.3
                    return i + (0 if ok else 3)
                tall = [r for _, r in sorted(enumerate(res), key=lambda x: score(x[0], x[1], True))]
                wide = [r for _, r in sorted(enumerate(res), key=lambda x: score(x[0], x[1], False))]
                # Posters are unique across the catalogue; backdrops only need to
                # differ from their own poster (they are rarely seen side by side).
                poster = next((r for r in tall if r["url"] not in used), tall[h % len(tall)])
                used.add(poster["url"])
                others = [r for r in wide if r["url"] != poster["url"]] or wide
                backdrop = others[h % min(len(others), 4)]
                out[c["code"]] = {"poster": poster["thumb"], "poster_full": poster["url"], "backdrop": backdrop["url"],
                                  "credit": {"title": poster["title"], "creator": poster["creator"],
                                             "license": poster["license"], "license_url": poster["license_url"],
                                             "landing": poster["landing"]}}
        return {"status": self.status, "images": out}
