# Voice-Emotion Complaint System (Full Stack)

**Students record a voice complaint. A 1D-CNN reads the emotion in their voice, and the case is triaged so Student Affairs sees urgent cases first.**

Final-year project at Albukhary International University (AIU), Malaysia, 2025. This repository is the complete app: Flask backend, PostgreSQL database, deep-learning model and web UI.

![CI](https://github.com/Rania-k/voice-emotion-complaints-fullstack/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![Flask](https://img.shields.io/badge/Flask-3.1-black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791)
![TensorFlow](https://img.shields.io/badge/TensorFlow%2FKeras-1D--CNN-orange)

| Student dashboard | Student Affairs dashboard |
|---|---|
| ![Student dashboard](docs/screenshots/03_student_dashboard.png) | ![Admin dashboard](docs/screenshots/06_admin_dashboard.png) |

> **The project is split into four repositories**
> | Repo | What it contains |
> |---|---|
> | **voice-emotion-complaints-fullstack** (this one) | The complete working app |
> | speech-emotion-recognition-cnn *(coming soon)* | The deep-learning model: training, honest evaluation, model card |
> | [voice-emotion-complaints-database](https://github.com/Rania-k/voice-emotion-complaints-database) | PostgreSQL schema (16 tables), ERD, migrations, seed data, analytics SQL |
> | [voice-emotion-complaints-frontend](https://github.com/Rania-k/voice-emotion-complaints-frontend) | The UI as a static site with a mock API. **[Live demo](https://rania-k.github.io/voice-emotion-complaints-frontend/)** |

---

## The problem

Text complaint forms treat every complaint the same. A student who is frightened or distressed waits in the same queue as a student reporting a broken projector. The urgency is in **how** they say it, and a form can't capture that.

## What the system does

```mermaid
flowchart LR
    A[🎙️ Student records<br/>voice in the browser] -->|webm upload| B[Flask API<br/>/api/predict]
    B --> C[ffmpeg → WAV 22.05 kHz<br/>2.5 s chunks, denoise if noisy]
    C --> D[Features per chunk<br/>ZCR + RMS + 20 MFCC = 2376]
    D --> E[1D-CNN<br/>5 emotions, softmax]
    E -->|average over chunks| F{Triage rule}
    F -->|angry / fear / sad| G[High priority<br/>+ live alert]
    F -->|neutral| H[Medium]
    F -->|happy| I[Low]
    G & H & I --> J[(PostgreSQL<br/>16 tables)]
    J --> K[PDF case report]
    J --> L[Student Affairs dashboard<br/>status, replies, alerts]
    J --> M[Student dashboard<br/>status, history]
```

**Students** can register, record a complaint (up to 3 minutes) in a chatbot-style page, follow its status, read replies, withdraw it, and see a summary of their emotions over time.

**Student Affairs (admin)** sees campus-wide emotion statistics, a complaints table they can filter by priority, live alerts for high-priority cases, status updates with an audit trail, replies to students, and a generated PDF report for each case.

## Screenshots

| | |
|---|---|
| ![Landing](docs/screenshots/01_landing.jpg) | ![Chatbot](docs/screenshots/04_chatbot.png) |
| Landing page | Voice and text chatbot |
| ![Complaints](docs/screenshots/07_admin_complaints.png) | ![Alerts](docs/screenshots/08_admin_alerts.png) |
| Complaint management (status, reply, report) | High-priority alerts |
| ![Status](docs/screenshots/05_complaint_status.png) | ![PDF report](docs/screenshots/09_pdf_report.png) |
| Student complaint tracking | Auto-generated PDF case report |

*The screenshots use synthetic demo data from `flask seed-demo`. Every name, ID and email in them is fake. The PDF shows a real model prediction on a test recording.*

## Tech stack

| Layer | Tools |
|---|---|
| Backend | Python, Flask 3 (blueprints, app factory), SQLAlchemy 2, Flask-Migrate/Alembic |
| Database | PostgreSQL 16: 16 tables, ENUM types, composite indexes, JSON columns |
| Deep learning | TensorFlow/Keras 1D-CNN (10.7 M parameters), librosa, noisereduce |
| Audio | Browser MediaRecorder → ffmpeg → 22.05 kHz mono WAV |
| Frontend | Jinja2 templates, Tailwind CSS, Alpine.js, ApexCharts, Chart.js |
| Reports | fpdf2 PDF generation, optional Google Web Speech transcription |
| Quality | pytest (26 tests), ruff, GitHub Actions CI with a Postgres service, Docker |

## Quick start

### Option A: Docker (simplest)

```bash
git clone https://github.com/Rania-k/voice-emotion-complaints-fullstack.git
cd voice-emotion-complaints-fullstack
docker compose up --build                         # app on http://localhost:8000
docker compose exec web flask seed-demo           # optional synthetic demo data
docker compose exec web flask create-admin        # your own admin account
```

### Option B: Local Python

Requirements: Python 3.11+, PostgreSQL, ffmpeg.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                  # then set SECRET_KEY and DATABASE_URL
createdb emotion_complaints
flask --app run.py db upgrade                         # create the 16 tables
flask --app run.py seed-demo                          # optional demo data
flask --app run.py create-admin                       # prompts for email and password
python run.py                                         # http://127.0.0.1:5000
```

Demo logins after `seed-demo`: `student1@demo.local` / `admin@demo.local`, password `demo-password-123`. These are for local demos only.

### Run the tests

```bash
pytest -q                                              # SQLite in memory, about 10 s
TEST_DATABASE_URL=postgresql://...  pytest -q          # same tests on PostgreSQL (CI does this)
```

The web tests replace the CNN with a small fake model, so they don't need a GPU. `tests/test_ml.py` also runs the real model whenever TensorFlow is installed.

## Project structure

```
app/
  __init__.py          app factory, CLI commands (create-admin, seed-demo)
  config.py            all settings from environment variables
  ml/
    features.py        audio -> 2376-value feature vector (matches training)
    emotion.py         lazy-loaded CNN, chunk averaging, triage rule
    audio.py           ffmpeg conversion
    report.py          PDF case report
  models/              16 SQLAlchemy models (users, audio, detection, cases, feedback)
  routes/
    auth.py            session login + role decorator
    main_routes.py     pages, student and admin actions
    model_routes.py    /api/predict, /api/health
  templates/ static/   UI
migrations/            Alembic: one clean initial schema
model/                 emotion_cnn.keras + scaler.json + labels.json
tests/                 pytest suite
```

## Engineering notes: what I fixed when publishing this

I didn't just copy the code as it was submitted. While preparing this repo I re-read it as a reviewer would and fixed these issues:

| # | Issue in the original FYP code | Why it mattered | Fix |
|---|---|---|---|
| 1 | **Sample-rate mismatch.** Audio was loaded at its native rate (`sr=None`). | Browser audio is 48 kHz, so each 2.5 s chunk gave 5,170 values, which were then silently cut to the 2,376 the model expects. The model was scoring scrambled features. On a test clip the prediction changed from 38% "angry" (spread across 3 classes) to 94% "angry" once this was fixed. | Always resample to 22,050 Hz (the training rate). A unit test checks that the vector is exactly 2,376 values. |
| 2 | `/api/predict` read `user_id` from the form. | Anyone could file complaints as any student. | The user comes from the server session only. A test checks that a spoofed ID is ignored. |
| 3 | `/admin/report/<id>` had no login check. | Anyone could download PDF reports containing student personal data. | Admin only. |
| 4 | `/update_alert_status` had no login check. | Anyone could dismiss alerts. | Admin only. |
| 5 | Admin password hard-coded in `run.py`; fallback `SECRET_KEY`. | Secrets in source control. | `flask create-admin` CLI. The app refuses to start without `SECRET_KEY`. |
| 6 | Every complaint raised a "high-priority" alert. | Alert fatigue defeats the purpose of triage. | Alerts only for high priority. |
| 7 | PDF printed probability 0.93 as "0.9%". | Misleading report. | Shown as 93.0%. |
| 8 | Model loaded twice at import (2 × 128 MB). | Slow start-up and double the memory. | One lazy, thread-safe loader. Re-saved without optimizer state: 43 MB `.keras`. |
| 9 | Hard-coded Windows path to `ffmpeg.exe`. | Ran on one laptop only. | `FFMPEG_PATH` env var, defaults to `ffmpeg` on PATH. |
| 10 | Preprocessing, feature and model tables were never written. | Half the schema was unused. | The pipeline now records denoising, timing, feature summaries and the model version. |
| 11 | Raw voice recordings kept forever. | Privacy risk. | Deleted after analysis unless `KEEP_RECORDINGS=1`. |
| 12 | Scaler and encoder stored as scikit-learn pickles. | Version lock-in, and unpickling runs code. | Stored as plain JSON (mean, scale, labels). Outputs are identical. |
| 13 | Front-end JavaScript errors: the landing and admin-login pages threw on load (scripts for forms that don't exist), and there was a 404 stylesheet link and an unused CDN script. | Broken scripts on two pages. | Removed. Every inline script now parses (`node --check`), and the frontend repo's browser tests assert zero JS errors on every page. |
| 14 | Status updates weren't validated; `requirements.txt` was UTF-16 and missing TensorFlow and librosa. | 500 errors; fresh installs failed. | Validation added; pinned, tested requirements. |

## About the model's accuracy

The CNN in `model/` was trained in Kaggle notebooks on RAVDESS, CREMA-D and TESS (5 classes: angry, fear, happy, neutral, sad). **I am deliberately not quoting the ~99% validation accuracy from those notebooks.** When I audited them, I found that it is inflated:

- the Kaggle copies of RAVDESS and TESS contain every recording twice, and
- each clip was augmented (noise, pitch) into several copies *before* the random train/test split,

so almost every test row had a near-identical twin in training. A speaker-independent re-evaluation (every voice in the test set unseen during training) is in progress and will be published in the model repository. Until then, treat the model as a working prototype, not a measured result.

## Responsible-AI notes

- **It's a triage aid, not a diagnosis.** The emotion label only changes queue priority. A person reads every complaint. The PDF report says this.
- **Acted speech vs. real speech.** Public emotion datasets are mostly actors reading fixed sentences. Real, spontaneous complaints in many accents will be harder.
- **Privacy by default.** Raw audio is deleted after analysis, and transcription (which sends audio to Google) is off unless you turn it on.
- **Still to do before real deployment:** CSRF tokens on forms, rate limiting, and consent and retention screens.

## Team

Final-year project, Group 6, Albukhary International University (2025): **Rania Kherba**, S M Asiful Islam Saky, Ahmed Dugje Kadiri.

## License

MIT. See [LICENSE](LICENSE). The AIU name and logo belong to the university and are used only to identify where the project was done.
