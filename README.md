# CoursePilot

FAST-NUCES elective recommender: ten recommender engines and a weighted hybrid, transcript-based grade prediction and improvement plans, behind a web interface with live course images.

**Developer:** Sobaan Nayyar · Individual implementation for the FAST-NUCES Recommender System course.

[![Verify CoursePilot](https://github.com/sobaannr/CoursePilot/actions/workflows/test.yml/badge.svg)](https://github.com/sobaannr/CoursePilot/actions/workflows/test.yml)

**Working implementation:** web interface embedded in Streamlit, ten recommender engines plus a hybrid, FAST transcript ingestion (typed PDF, scanned PDF or photo via offline OCR, CSV, text), grade prediction, a 74-row source-tracked catalogue, 428 recognised FAST course codes, offline evaluation, FastAPI services, tests and human-study collection/import tools. The original explainable TF-IDF screen is kept as `app_classic.py`.

**Status and appropriate claims:** no real student data has been collected. Ratings, reviews, enrolments, grade distributions and every collaborative, demographic, context-aware and popularity signal come from a **deterministic simulated cohort of 600 students** (`coursepilot/cohort.py`); the interface labels them as simulated. The 2026 national catalogue is not a verified Karachi 2023-batch elective list. Credits not stated in the source are null. Do not present the demo metrics as human-study results or the candidate pool as confirmed semester offerings.

## What it does

- **Transcript upload.** Reads FAST-NUCES transcripts: portal PDFs, scanned PDFs and photos (offline OCR with skew-tolerant reconstruction of the two-semester layout), CSV or pasted text. Understands codes such as `CS 1002`, status grades `S` (passed, non-credit), `I` (in progress) and `W`, and ignores non-FAST courses. Every row can be corrected before analysis. Nothing is stored on the server.
- **Grade prediction.** Every course is mapped to ten skill areas. Four predictors (skill aptitude from the transcript, user-kNN, item-kNN, matrix factorisation) are stacked with non-negative least squares to predict the grade in each eligible elective and rank **where you will score highest**, with a likely range and the chance of an A-/A.
- **Where improvement is required.** Weak skill areas with the low grades behind them, the electives they affect, a study tactic and resources, failed or blocking courses, locked electives and their missing prerequisites, and a projected CGPA.
- **Ten engines + hybrid.** Content-based (TF-IDF), user-based CF, item-based CF, matrix factorisation (collective ALS with transcript fold-in), transcript/grade prediction, context-aware (contextual pre-filtering by goal and year, workload and theory/hands-on fit), knowledge/constraint-based, popularity (Bayesian weighted rating), demographic and session-based. The weighted hybrid runs after a prerequisite cascade; courses being taken now count as done for prerequisites. Weights can be tuned live in **RS Lab → Hybrid mixer**.
- **Interface.** Course cards with live Creative Commons photos from Openverse (credited, cached in `data/cache/images.json`, with offline fallbacks), course pages with predicted grade, per-engine explanations, grade and rating histograms, 1–10 ratings that feed the collaborative engines, saved courses, search and topic browsing, automatic dark mode and phone layout.

## Run locally

Python 3.12 is recommended. From the project directory:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8517
```

After installing dependencies, double-click `Start CoursePilot.cmd`, or run the last command above, and open http://127.0.0.1:8517. `app.py` starts the CoursePilot web app (`coursepilot/webapp.py`) on port 8600 in the background and shows it full-screen inside Streamlit; the first load takes a few seconds while the models build, and port 8600 must be free. Stop with Ctrl+C. No API key or remote model is required.

The original Streamlit screen is still available:

```powershell
.venv\Scripts\python.exe -m streamlit run app_classic.py --server.port 8518
```

OCR (`rapidocr_onnxruntime`) is listed in `requirements.txt`. Without it, scanned transcripts get a clear message and typed PDFs, CSV and text still work. Reading a scan takes roughly 25 seconds on a laptop CPU.

On macOS/Linux, replace `.venv\Scripts\python.exe` with `.venv/bin/python`. `requirements-lock.txt` records an earlier installed environment; the smaller requirements files describe direct dependencies. Package installation and the first image lookup need internet; recommendation and OCR do not.

## First demo (two minutes)

1. Open **My transcript → Try the sample transcript** (`data/sample_transcript.csv`), check the rows and choose **Analyse my transcript**.
2. Read the skill radar, **Where you'll score highest** and **Where improvement is required**.
3. Go to **Discover**: each row comes from a different engine. Open a course to see the predicted grade, per-engine contributions and how to score higher.
4. Rate a course 1–10 and watch the collaborative rows change. Set interests and a career goal in **Preferences** to switch on the content-based and context-aware engines.
5. Open **RS Lab** for the engine descriptions, the live hybrid mixer and the offline evaluation.

For the classic screen (`app_classic.py`): select **AI engineer** or **My own profile**, choose completed courses and click **Find my courses**; expand an explanation to see term contributions reconstruct the cosine score.

## Reproduce checks and experiments

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m coursepilot.evaluate
.venv\Scripts\python.exe scripts\build_report.py
```

`pytest` covers the classic ranker, API, study tools, transcript parsing (FAST two-column layout, status grades, OCR-style misreads and row reconstruction), all engines, grade prediction, improvement plans and the web API. The RS Lab evaluation runs at startup on held-out simulated students: grade RMSE, rating RMSE, and Precision/Recall/Hit-rate/NDCG@10 per engine. The classic benchmark results are in `output/evaluation/` (`metrics.json`, `per_profile.csv`, `RESULTS.md`). The report generator uses actual results and never fabricates human metrics.

## Local APIs

Web app API (used by the interface):

```powershell
.venv\Scripts\python.exe -m uvicorn coursepilot.webapp:app --host 127.0.0.1 --port 8600
```

Routes: `GET /api/catalogue`, `GET /api/images`, `POST /api/transcript/parse`, `POST /api/recommend`, `POST /api/course/{code}`, `GET /api/lab`, `POST /api/lab/ranking`. Schema at http://127.0.0.1:8600/docs.

Classic ranker API:

```powershell
.venv\Scripts\python.exe -m uvicorn coursepilot.api:app --host 127.0.0.1 --port 8017
```

Routes: `GET /health`, `GET /courses`, `POST /recommend`. Example body:

```json
{"query":"build personalized recommendations","interests":{"recommender systems":5,"machine learning":2},"completed":["CS1002","CL1002","CS1004","CL1004","CS2001","CL2001"],"k":5,"method":"hybrid","alpha":0.75}
```

Both APIs are stateless and intended for local/course demos; public hosting would require operational review and request limits.

## Docker

```sh
docker build -t coursepilot .
docker run --rm -p 127.0.0.1:8501:8501 -p 127.0.0.1:8600:8600 coursepilot
```

Open http://127.0.0.1:8501. Both ports must be published because the browser loads the embedded interface from port 8600. Docker configuration is supplied but the version 2.0 image has not been built or run; see `docs/VERIFICATION.md` for what was exercised earlier.

## What is included

| Path | Purpose |
|---|---|
| `app.py` | Streamlit entry point: starts and shows the web interface |
| `app_classic.py` | Original Streamlit recommendation, catalogue, experiments and study screen |
| `web/` | Web interface (HTML, CSS, vanilla JavaScript; no build step) |
| `coursepilot/webapp.py` | Web API serving the interface |
| `coursepilot/recsys.py` | Ten engines, hybrid, grade prediction, improvement plans, offline evaluation |
| `coursepilot/cohort.py` | Deterministic simulated cohort (grades, ratings, programme, goal, year) |
| `coursepilot/transcript.py` | FAST transcript parsing, OCR row reconstruction and course matching |
| `coursepilot/skills.py` | Skill areas, topic-to-skill weights and FAST general courses |
| `coursepilot/images.py` | Openverse image lookup and cache |
| `coursepilot/engine.py`, `api.py`, `evaluate.py`, `study.py` | Classic TF-IDF ranker, API, metrics and study tools |
| `data/courses.json`, `.csv` | 74 source-tracked entries; 54 candidate electives |
| `data/fast_courses.json` | 428 recognised FAST course codes (built by `scripts/build_fast_courses.py`) |
| `data/sample_transcript.csv` | Fictional sample transcript |
| `data/curation.tsv` | Editable descriptions, topic tags and project roles |
| `data/evaluation/benchmark_demo.json` | 18 explicitly fictional labelled profiles |
| `scripts/build_report.py` | Generate a three-page report locally from evaluation results |
| `docs/` | Methodology, data card, human-study protocol and demo notes |
| `tests/` | Functional, API, data, metric, UI, transcript and recommender checks |

## Real student evaluation

Follow `docs/HUMAN_STUDY.md`. The classic screen can prepare an unranked judgment packet before recommendations are shown. No response is sent anywhere automatically.

```powershell
.venv\Scripts\python.exe scripts\import_human_study.py --profiles data/human/private/profiles.json --ratings data/human/private/ratings.csv
.venv\Scripts\python.exe -m coursepilot.evaluate --benchmark data/human/private/benchmark.json --output output/human_evaluation
.venv\Scripts\python.exe scripts\summarize_feedback.py --input data/human/private/shortlist_feedback.csv --output output/human_evaluation/feedback_summary.json
.venv\Scripts\python.exe scripts\build_report.py --human-metrics output/human_evaluation/metrics.json --feedback-summary output/human_evaluation/feedback_summary.json
```

Independent catalogue judgments and post-ranking feedback are different studies. Do not mix the files or use partial shortlist feedback to claim Recall@K. Replacing the simulated cohort with real, consented grades and ratings is the main open step for version 2.0.

## Data provenance and appropriate claims

The official [FAST programme page](https://nu.edu.pk/Admissions/ProgramOffered) links to the [2026 computing catalogue](https://drive.google.com/file/d/1lEyDHS2W41ixoCpD0wQdmYW7yaZeCAy9/view). Source page numbers and a source checksum are preserved. No source claims semester availability. We deliberately preserve the discrepancy between the source's core/elective labels and the project candidate roles.

Download the source PDF to `data/sources/fast_computing_catalogue_2026.pdf` and run `python scripts/build_catalogue.py` to rebuild. `data/fast_courses.json` combines the catalogue's course index with FAST general-education, maths, science and lab codes as printed on FAST transcripts. Downloaded source PDFs are excluded from this public repository. Catalogue changes invalidate the evaluation fingerprint until judgments are revalidated.

Course photos are Creative Commons images found through Openverse and credited on each course page; they illustrate topics and do not depict FAST-NUCES courses.

This repository publishes source code, simulated and authored diagnostic results. No public application deployment, student recruitment or course submission is claimed.

## Architecture

```mermaid
flowchart TD
    ST[Streamlit app.py] --> WEB[Web interface]
    WEB --> API[coursepilot.webapp API]
    API --> TR[Transcript parser + OCR]
    API --> HUB[CourseHub: 10 engines + hybrid]
    TR --> HUB
    HUB --> CB[Content TF-IDF engine]
    HUB --> CF[kNN, ALS, context, demographic, popularity, session]
    CF --> COH[Simulated cohort]
    HUB --> GP[Grade prediction + improvement plans]
    HUB --> DATA[Source-tracked catalogue and prerequisites]
    HUB --> EVAL[Offline evaluation on held-out simulated students]
    CLASSIC[app_classic.py / coursepilot.api] --> CB
```

The server is stateless: transcripts, ratings and preferences live in the browser and are sent with each request. There is no student-account database or external model dependency.

## Credits

- FAST-NUCES 2026 computing catalogue: course identities and prerequisite references.
- scikit-learn, NumPy, SciPy, pandas: TF-IDF, numerical work and sparse vectors.
- Streamlit, FastAPI, Pydantic, Uvicorn: application shell, APIs and validation.
- RapidOCR / ONNX Runtime, pypdf, pypdfium2: transcript OCR, PDF text extraction and rendering.
- Openverse: Creative Commons course photos, credited on each course page; Picsum photos as fallback.
- Google Fonts (Plus Jakarta Sans): interface typeface.
- pytest, HTTPX, Streamlit AppTest, ReportLab: verification and report generation.

## Public repository scope

Includes runnable source, tests, dependency specifications, CI/Docker configuration, curated catalogue data, a fictional sample transcript, fictional benchmarks, a simulated cohort generator and reproducible evaluation outputs. Original assignment documents, downloaded source PDFs, real transcripts, CVs, interview notes, private study responses, logs, virtual environments and submission archives are excluded.
