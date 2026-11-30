"""CoursePilot web app: IMDb-style UI + multi-engine recommender API.

Run:  .venv\\Scripts\\python.exe -m uvicorn coursepilot.webapp:app --host 127.0.0.1 --port 8600
Stateless: transcripts are parsed in memory and never written to disk.
"""
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Literal
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from .catalogue import ROOT
from .images import ImageResolver
from .recsys import DEFAULT_WEIGHTS, CourseHub
from .transcript import MAX_BYTES, parse_transcript

WEB = ROOT / "web"


@asynccontextmanager
async def lifespan(_app):
    hub()
    images()
    yield


app = FastAPI(title="CoursePilot", version="2.0.0", lifespan=lifespan,
              description="IMDb-style course discovery with ten recommender engines and transcript-based grade prediction.")


@lru_cache(maxsize=1)
def hub():
    return CourseHub()


@lru_cache(maxsize=1)
def images():
    r = ImageResolver(hub().courses)
    r.start()
    return r


class Row(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: str | None = Field(default="", max_length=20)
    title: str | None = Field(default="", max_length=200)
    credits: float | None = Field(default=None, ge=0, le=12)
    grade: str | None = Field(default=None, max_length=4)
    points: float | None = Field(default=None, ge=0, le=4)
    semester: str | None = Field(default=None, max_length=40)


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    query: str = Field(default="", max_length=5000)
    interests: dict[str, float] = Field(default_factory=dict)
    goal: Literal["industry", "research", "startup", "higher studies"] = "industry"
    program: Literal["BS CS", "BS AI", "BS DS", "BS SE", "BS CY"] = "BS CS"
    year: Literal[3, 4] = 4
    workload: Literal["light", "balanced", "heavy"] = "balanced"
    style: float = Field(default=.5, ge=0, le=1)
    challenge: Literal["easy", "balanced", "challenging"] = "balanced"


class StudentIn(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)
    transcript: list[Row] = Field(default_factory=list, max_length=200)
    profile: ProfileIn = Field(default_factory=ProfileIn)
    ratings: dict[str, float] = Field(default_factory=dict)
    recent: list[str] = Field(default_factory=list, max_length=20)
    weights: dict[str, float] = Field(default_factory=dict)
    k: int = Field(default=12, ge=1, le=54)


def _args(body: StudentIn):
    return ([r.model_dump() for r in body.transcript], body.profile.model_dump(),
            body.ratings, body.recent)


@app.get("/health")
def health():
    return {"status": "ok", "dataset_version": hub().content.version, "build_seconds": hub().build_seconds}


@app.get("/api/catalogue")
def catalogue():
    return hub().catalogue()


@app.get("/api/images")
def image_map():
    return images().mapping()


@app.post("/api/transcript/parse")
async def parse(file: UploadFile | None = File(default=None), text: str | None = Form(default=None)):
    try:
        if file is not None:
            data = await file.read(MAX_BYTES + 1)
            result = parse_transcript(data, file.filename or "")
        elif text:
            result = parse_transcript(text[:200_000])
        else:
            raise HTTPException(422, "Upload a file or paste transcript text.")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:  # malformed PDFs etc.
        raise HTTPException(422, f"Could not read this file: {exc.__class__.__name__}") from exc
    for r in result["rows"]:
        r.pop("source_line", None)
    return result


@app.post("/api/recommend")
def recommend(body: StudentIn):
    weights = {k: v for k, v in body.weights.items() if k in DEFAULT_WEIGHTS}
    return hub().recommend(*_args(body), weights=weights or None, k=body.k)


@app.post("/api/course/{code}")
def course(code: str, body: StudentIn):
    try:
        return hub().course_detail(code.upper(), *_args(body))
    except KeyError:
        raise HTTPException(404, "Unknown course")


@app.get("/api/lab")
def lab():
    return hub().evaluation


class WeightsIn(BaseModel):
    weights: dict[str, float] = Field(default_factory=dict)


@app.post("/api/lab/ranking")
def lab_ranking(body: WeightsIn):
    w = {k: max(0.0, min(1.0, float(v))) for k, v in body.weights.items() if k in DEFAULT_WEIGHTS}
    return {"ranking": hub().ranking_metrics(w or None)}


@app.get("/api/sample-transcript")
def sample():
    return FileResponse(ROOT / "data" / "sample_transcript.csv", media_type="text/csv",
                        filename="sample_transcript.csv")


app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/")
def index():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
